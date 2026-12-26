"""Durable admission and at-most-once worker start for paid searches."""
import re
import time
from uuid import uuid4
import logging
from django.conf import settings
from django.core.cache import caches
from django.db import DatabaseError, IntegrityError, transaction, close_old_connections
from django.utils import timezone
from rest_framework.response import Response
from apps.core.exceptions import PlatformAPIError
from . import events, jobs, job_store, telemetry
from .models import SearchConversation, SearchRun
from .provider import ProviderError

_logger = logging.getLogger(__name__)


def conversation_history(conversation, limit=4):
    """The previous questions in one thread, oldest first.

    Read from the thread's own turns, never from client state: that is what
    makes a new conversation start with no memory of another one.
    """
    runs = SearchRun.objects.filter(conversation=conversation, owner_id=conversation.owner_id).exclude(encrypted_payload="").order_by("-created_at", "-pk")[:limit]
    questions = []
    for run in reversed(list(runs)):
        try:
            question = job_store.decode(run.encrypted_payload).get("question", "")
        except ProviderError:
            continue
        if question:
            questions.append(question)
    return questions


def resolve_conversation(request, payload):
    """The thread this ask belongs to, created on its first message."""
    requested = payload.pop("conversation_id", None)
    if requested:
        conversation = SearchConversation.objects.filter(owner=request.user, pk=requested).first()
        if conversation is None:
            raise PlatformAPIError("گفت‌وگو پیدا نشد.", code="NOT_FOUND", status_code=404)
        payload["history"] = conversation_history(conversation)
        return conversation
    # No thread named: this is the first message of a new one. Its history is
    # whatever the client sent (older builds), and it starts that thread.
    return SearchConversation.objects.create(owner=request.user, title=str(payload.get("question", ""))[:200])


def _capacity():
    return max(1, min(settings.AI_LAB_MAX_CONCURRENT_SLOTS, settings.AI_LAB_MAX_CONCURRENT_JOBS))


def _slot_names():
    return [f"ai-lab:slot:{n}" for n in range(_capacity())]


def _acquire_slot(job_id):
    """Take the first free slot, or None when every slot is busy.

    Slots live in the shared cache, so this is the same gate for every web
    process and worker; the persisted SearchRun.slot column is the backstop
    when the cache is lost."""
    cache = caches["throttle"]
    for candidate in _slot_names():
        persisted = SearchRun.objects.filter(slot=candidate, status__in=["admitting", "queued", "running"]).exclude(pk=job_id).first()
        if persisted:
            alive = jobs.read(str(persisted.pk), persisted.owner_id)
            if alive and alive.get("status") == "running":
                continue
        owner = cache.get(candidate)
        if owner:
            record = cache.get(f"ai-lab:job:{owner}")
            if record:
                jobs.read(owner, record["user_id"])
            if not record or record.get("status") != "running":
                if cache.get(candidate) == owner:
                    cache.delete(candidate)
        if cache.add(candidate, job_id, jobs.LEASE):
            return candidate
    return None


def dispatch(run, slot):
    """Hand an admitted search to its executor.

    There is no queue. A search either has a slot and starts now, or the
    request is refused so the caller can retry in seconds. Parking a user for
    minutes and then failing them was worse than an honest 429.
    """
    job_id = str(run.pk)
    run.slot = slot
    record = job_store.snapshot(run)
    # The moment the job was handed to a worker, so the wait a user sees can
    # be split into "waited for a slot" and "waited for a worker to pick it up".
    record["promoted_at"] = time.time()
    caches["throttle"].set(f"ai-lab:job:{job_id}", record, jobs.TTL)
    try:
        events.append(job_id, {"type": "snapshot", "job": jobs.public(record)})
    except ProviderError:
        pass
    if settings.AI_LAB_EXECUTOR == "celery":
        from .tasks import enqueue_search
        enqueue_search(job_id)
    elif settings.AI_LAB_EXECUTOR == "thread":
        # In-process threads: one lexicon per process, shared by every
        # concurrent search, instead of one process per search.
        from .views import _executor
        _executor.submit(execute, job_id)
    else:
        raise ProviderError("SEARCH_WORKER_NOT_CONFIGURED")


def submit(request, payload):
    client_id=request.data.get("request_id") or str(uuid4())
    if not isinstance(client_id,str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",client_id):
        raise PlatformAPIError("شناسهٔ درخواست معتبر نیست.",code="INVALID",status_code=400)
    # The digest covers the client payload, including its thread, so a retried
    # request never creates a second conversation or a changed one.
    digest=job_store.digest(payload)
    previous=SearchRun.objects.filter(owner=request.user,client_id=client_id).first()
    if previous:
        if previous.payload_digest!=digest:
            raise PlatformAPIError("شناسهٔ درخواست قبلاً برای سؤال دیگری استفاده شده است.",code="IDEMPOTENCY_CONFLICT",status_code=409)
        body={"job_id":str(previous.pk)}
        if previous.conversation_id:
            body["conversation_id"]=str(previous.conversation_id)
        response=Response(body,status=202)
        response["Cache-Control"]="private, no-store"
        return response
    live=jobs.active(request.user.pk)
    if live:
        raise PlatformAPIError("جست‌وجوی قبلی هنوز در حال اجراست.",code="AI_LAB_BUSY",status_code=429,details={"job_id":live["job_id"]})
    from apps.ai_wallet.services import get_wallet,reconcile
    # Persist recovery of terminal usage before admission's transaction can
    # reject a depleted account and roll back the new SearchRun.
    reconcile(get_wallet(request.user))
    # Fail before admission if the event backend cannot serve this deployment.
    events.last_sequence(uuid4())
    try:
        with transaction.atomic():
            conversation = resolve_conversation(request, payload)
            run=SearchRun.objects.create(owner=request.user,client_id=client_id,conversation=conversation,
                                        payload_digest=digest,
                                        encrypted_payload=job_store.encode(payload),heartbeat_at=timezone.now())
            SearchConversation.objects.filter(pk=conversation.pk).update(updated_at=run.created_at)
            from apps.ai_wallet.services import start_search
            start_search(request.user,run.pk)
    except IntegrityError:
        previous=SearchRun.objects.filter(owner=request.user,client_id=client_id).first()
        if previous and previous.payload_digest==digest:
            return Response({"job_id": str(previous.pk), "conversation_id": str(previous.conversation_id)}, status=202)
        raise PlatformAPIError("جست‌وجوی دیگری در حال پذیرش است.",code="AI_LAB_BUSY",status_code=429) from None
    cache,job_id=caches["throttle"],str(run.pk)
    user_lock=f"ai-lab:user:{request.user.pk}"
    try:
        if not cache.add(user_lock,job_id,jobs.LEASE):
            raise PlatformAPIError("جست‌وجوی قبلی هنوز در حال اجراست.",code="AI_LAB_BUSY",status_code=429)
        slot=_acquire_slot(job_id)
        quota=f"ai-lab:budget:{request.user.pk}:{timezone.now():%Y%m%d%H}"
        cache.add(quota,0,3700)
        if cache.incr(quota)>settings.AI_LAB_HOURLY_LIMIT:
            raise PlatformAPIError("سقف جست‌وجوی ساعتی پر شده است.",code="AI_LAB_LIMIT",status_code=429)
        if not slot:
            # Capacity is full. A user is never parked in a queue: waiting
            # minutes for a slot and then failing is worse than an immediate
            # answer the client can retry in a couple of seconds.
            raise PlatformAPIError("ظرفیت جست‌وجوی هم‌زمان پر است؛ چند ثانیهٔ دیگر دوباره تلاش کنید.",
                code="AI_LAB_BUSY",status_code=429,details={"retry_after":2})
        run.slot=slot
        run.status="queued"
        try:
            with transaction.atomic():
                run.save(update_fields=["slot","status"])
        except IntegrityError:
            raise PlatformAPIError("ظرفیت جست‌وجوی هم‌زمان پر است.",code="AI_LAB_BUSY",status_code=429) from None
        dispatch(run,slot)
    except Exception:
        # A broker acknowledgement can be lost after a worker started. Never
        # overwrite that running job or create an automatic second paid run.
        changed=SearchRun.objects.filter(pk=run.pk,status__in=["admitting","queued"]).update(status="failed",
            finished_at=timezone.now(),encrypted_result=job_store.encode({"status":"failed","error":{"code":"SEARCH_ADMISSION_FAILED"}}))
        if changed:
            from apps.ai_wallet.services import settle
            settle(run.pk,outcome="admission_failed")
            cache.delete(f"ai-lab:job:{job_id}")
            jobs.release(job_id,request.user.pk,run.slot or None)
            raise
    body={"job_id":job_id,"conversation_id":str(conversation.pk)}
    response=Response(body,status=202)
    response["Cache-Control"]="private, no-store"
    return response


def execute(job_id):
    close_old_connections()
    try:
        with transaction.atomic():
            run=SearchRun.objects.select_for_update().select_related("owner").get(pk=job_id)
            if run.status!="queued" or run.started_at is not None:
                return  # Duplicate queue delivery never repeats paid work.
            if run.cancel_requested:
                raise ProviderError("SEARCH_CANCELLED")
            run.status="running";run.started_at=timezone.now();run.heartbeat_at=run.started_at
            run.save(update_fields=["status","started_at","heartbeat_at"])
        from .views import _run, require_lab
        require_lab(run.owner)
        _run(str(run.pk),run.owner,job_store.decode(run.encrypted_payload),run.slot,durable=True)
    except Exception as exc:
        telemetry.log_failure(job_id, exc, stage="worker_start")
        code=getattr(exc,"code","EXPERIMENT_FAILED")
        if not isinstance(code,str) or not re.fullmatch(r"[A-Z_]{1,64}",code):code="EXPERIMENT_FAILED"
        details=getattr(exc,"details",None)
        error={"code":code, **({"details":details} if details else {})}
        values={"status":"failed","error":error}
        # A soft time limit kills the in-flight query; reset the aborted
        # connection so the failure is still settled and persisted instead of
        # raising a second ProgrammingError and leaving the run "running".
        from .views import flush_with_retry, reset_database_connection
        reset_database_connection()
        run=flush_with_retry(
            lambda: SearchRun.objects.filter(pk=job_id).first(),
            f"failure load {job_id}",
        )
        if run and run.status in {"queued","running"}:
            from apps.ai_wallet.services import settle
            flush_with_retry(lambda: settle(run.pk,outcome="failed"),
                             f"failure settle {job_id}")
            run.status="failed";run.finished_at=timezone.now();run.encrypted_result=job_store.encode(values)
            flush_with_retry(
                lambda: run.save(update_fields=["status","finished_at","encrypted_result"]),
                f"failure persist {job_id}",
            )
            record=job_store.snapshot(run)
            caches["throttle"].set(f"ai-lab:job:{job_id}",record,jobs.TTL)
            try:events.append(job_id,{"type":"complete","job":jobs.public(record)})
            except ProviderError:pass
            jobs.release(str(job_id),run.owner_id,run.slot or None)
    finally:
        close_old_connections()
        # The slot this search held is released by _run; there is no waiting
        # queue to hand it to, so nothing else has to happen here.
