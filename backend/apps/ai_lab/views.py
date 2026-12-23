from concurrent.futures import ThreadPoolExecutor
import logging
from threading import Event, Lock, Thread
import time
from types import SimpleNamespace
from uuid import uuid4
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.core.cache import caches
from django.db import DatabaseError, IntegrityError, close_old_connections, connections, transaction
from django.db.models import Count
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.utils.decorators import method_decorator
from rest_framework import serializers
from rest_framework.pagination import CursorPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.exceptions import PlatformAPIError
from .access import allowed, require_search_plan
from .provider import MODEL_ALIASES, ProviderError, configured_models
from .retrieval import SOURCES
from .services import answer
from . import jobs, job_store
from .models import SearchConversation, SearchRun
from . import telemetry
from .workflow import apply_event

_executor = ThreadPoolExecutor(
    max_workers=max(1, settings.AI_LAB_EXECUTOR_THREADS or min(settings.AI_LAB_MAX_CONCURRENT_SLOTS,
                                                             settings.AI_LAB_MAX_CONCURRENT_JOBS)),
    thread_name_prefix="reference-lab")
_instance = uuid4().hex
TTL = jobs.TTL
_logger = logging.getLogger(__name__)


def reset_database_connection():
    """Drop an aborted/unusable DB connection before persisting a terminal state.

    A Celery soft time limit interrupts the Python signal handler while a
    query is in flight, leaving the worker's shared connection in an aborted
    state. Every later query (wallet settlement, SearchRun persistence) then
    fails with ``ProgrammingError`` and the failure outcome never reaches the
    user or the wallet. Closing the connection makes Django open a fresh one;
    connections owned by an active ``atomic()`` block (tests, request
    transactions) are left alone so their rollback semantics stay intact.
    """
    for conn in connections.all(initialized_only=True):
        if conn.in_atomic_block:
            continue
        try:
            conn.close()
        except Exception:
            _logger.warning("ai_lab connection close failed", exc_info=True)
    try:
        close_old_connections()
    except Exception:
        _logger.warning("ai_lab connection reset failed", exc_info=True)


def flush_with_retry(action, description):
    """Run a terminal DB write; after a dropped query retry once on a fresh connection."""
    for attempt in (0, 1):
        try:
            return action()
        except DatabaseError:
            if attempt:
                _logger.exception("ai_lab %s failed after retry", description)
                reset_database_connection()
                return None
            reset_database_connection()


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(min_length=3)
    model = serializers.ChoiceField(choices=list(MODEL_ALIASES))
    sources = serializers.ListField(child=serializers.ChoiceField(choices=list(SOURCES)), min_length=1, max_length=1,
                                    default=lambda: ["uptodate"])
    history = serializers.ListField(child=serializers.CharField(), max_length=4, default=list)
    conversation_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_conversation_id(self, value):
        # The admission payload is JSON-encoded and hashed, so keep the thread
        # reference as its canonical string.
        return str(value) if value else None
    request_id = serializers.RegexField(r"^[A-Za-z0-9_.:-]{1,128}$",required=False)

    def validate_sources(self, value):
        return list(dict.fromkeys(value))

    def validate_question(self, value):
        import re
        if re.search(r"sk-[A-Za-z0-9_-]{16,}", value):
            raise serializers.ValidationError("کلید API را در گفت‌وگو وارد نکنید.")
        return value

    def validate_history(self, value):
        for question in value:
            self.validate_question(question)
        return value


def require_lab(user):
    if not settings.AI_LAB_ENABLED or not allowed(user):
        raise PlatformAPIError("سرچ هوشمند برای حساب شما فعال نیست.", code="AI_LAB_DISABLED", status_code=403)


@sensitive_variables()
def _run(job_id, user, payload, slot, *, durable=False):
    cache = caches["throttle"]
    key = f"ai-lab:job:{job_id}"
    initial = cache.get(key) or {}
    created = initial.get("created_at")
    now = time.time()
    queue_wait_ms = max(0, (now - created) * 1000) if isinstance(created, (int, float)) else 0
    # Split the wait the user experienced into the part spent queueing for a
    # slot and the part spent waiting for a free worker after promotion. The
    # slot count and the Celery worker count are configured separately, so a
    # queue that looks slot-starved may be worker-starved instead.
    promoted = initial.get("promoted_at")
    if isinstance(promoted, (int, float)) and isinstance(created, (int, float)):
        promoted = min(promoted, now)
        slot_wait_ms = max(0, (promoted - created) * 1000)
        broker_wait_ms = max(0, (now - promoted) * 1000)
    else:
        slot_wait_ms, broker_wait_ms = queue_wait_ms, 0
    trace = telemetry.Trace(queue_wait_ms=queue_wait_ms, slot_wait_ms=slot_wait_ms,
                            broker_wait_ms=broker_wait_ms,
                            credit_reservation_id=job_id if durable else None)
    last_stage = "starting"
    close_old_connections()
    stopped, state_lock = Event(), Lock()
    cancelled = Event()
    last_cancel_check = 0
    draft_buffer = None
    delivery_failed = False
    def journal(event):
        nonlocal delivery_failed
        if durable and not delivery_failed:
            from .events import append
            try:
                append(job_id,event)
            except ProviderError:
                # A transport outage must not discard a completed, durable
                # clinical result or replay a paid provider request.
                delivery_failed=True
    def check_cancelled(*, force=False):
        nonlocal last_cancel_check
        if cancelled.is_set():
            raise ProviderError("SEARCH_CANCELLED")
        if durable:
            now=time.monotonic()
            if not force and now-last_cancel_check < max(.02,settings.AI_LAB_CANCEL_POLL_SECONDS):
                return
            last_cancel_check=now
            try:
                requested = cache.get(f"ai-lab:cancel:{job_id}")
            except Exception:
                from .models import SearchRun
                requested = SearchRun.objects.filter(pk=job_id,cancel_requested=True).exists()
            if cancelled.is_set() or requested:
                raise ProviderError("SEARCH_CANCELLED")
    def touch(stage=None):
        record = jobs.read(job_id, user.pk, verify_sql=False)
        if not record or record.get("status") != "running":
            raise ProviderError("EXPERIMENT_EXPIRED")
        record["heartbeat_at"] = time.time()
        if stage and record.get("stage") != stage:
            record["stage"] = stage
            seen = record.setdefault("stages_seen", [])
            if stage not in seen:
                seen.append(stage)
            record["revision"] = record.get("revision", 0) + 1
            journal({"type":"progress","stage":stage})
        cache.set(key, record, TTL)
        for lease in [f"ai-lab:user:{user.pk}", slot]:
            if lease and cache.get(lease) == job_id:
                cache.touch(lease, jobs.LEASE)
    def progress(stage):
        nonlocal last_stage
        check_cancelled()
        last_stage = stage
        if draft_buffer is not None:
            draft_buffer.flush()
        with state_lock:
            touch(stage)
    def heartbeat():
        try:
            while not stopped.wait(10):
                try:
                    with state_lock:
                        if stopped.is_set():
                            return
                        touch()
                        if durable or initial.get("history_saved"):
                            from .models import SearchRun
                            if durable and SearchRun.objects.filter(pk=job_id,cancel_requested=True).exists():
                                cancelled.set()
                            SearchRun.objects.filter(pk=job_id,status="running").update(heartbeat_at=timezone.now())
                except Exception:
                    return
        finally:
            from django.db import connections
            connections.close_all()
    def publish(event):
        check_cancelled()
        with state_lock:
            record = jobs.read(job_id, user.pk, verify_sql=False)
            if not record or record.get("status") != "running":
                raise ProviderError("EXPERIMENT_EXPIRED")
            findings = list(record.get("findings", []))
            seen = {finding["id"]:index for index,finding in enumerate(findings)}
            changed=[]
            for citation in event["citations"]:
                finding_id = f'{event["part_index"]}:{event["article_id"]}:{citation["source_id"]}'
                if finding_id in seen:
                    index=seen[finding_id]
                    if findings[index]["citation"]!=citation:
                        findings[index]={**findings[index],"citation":citation}
                        changed.append(findings[index])
                    continue
                if len(findings) >= jobs.MAX_FINDINGS:
                    record["findings_limited"] = True
                    break
                findings.append({"id": finding_id, "sequence": len(findings) + 1, "part_index": event["part_index"],
                    "question_fa": event["question_fa"], "article_id": event["article_id"],
                    "published_at": time.time(), "citation": citation})
                seen[finding_id]=len(findings)-1
                changed.append(findings[-1])
            if findings:
                record.setdefault("first_result_ms", max(0, round((time.time() - record["created_at"]) * 1000)))
            record.update(findings=findings, heartbeat_at=time.time(), revision=record.get("revision", 0) + 1)
            cache.set(key, record, TTL)
            if changed:
                journal({"type":"sources","findings":changed})
    def observe(event):
        with state_lock:
            record = jobs.read(job_id, user.pk, verify_sql=False)
            if not record or record.get("status") != "running":
                raise ProviderError("EXPERIMENT_EXPIRED")
            record.update(workflow=apply_event(record.get("workflow", []), event),
                          heartbeat_at=time.time(), revision=record.get("revision", 0) + 1)
            cache.set(key, record, TTL)
    def finish(values):
        trace.mark("answer_ready_ms")
        if draft_buffer is not None:
            if values.get("status") == "complete":draft_buffer.flush()
            else:draft_buffer.discard()
        result = values.get("result") or {}
        if values.get("status") == "complete":
            from apps.ai_feedback.services import save_answer
            # Durable jobs already contain the trusted final snapshot. The
            # separate feedback DB is populated by its authenticated endpoint,
            # so its connection latency cannot delay the clinical answer.
            values["feedback_available"] = bool(settings.AI_LAB_FEEDBACK_ENABLED) if durable else save_answer(job_id, user, payload["question"], result)
        parts = result.get("parts", [])
        trace.finish(values["status"], answer_complete=bool(parts) and all(
            part.get("status") == "answered" and part.get("items") for part in parts))
        if durable:
            from apps.ai_wallet.services import settle
            # A soft time limit interrupts the original query; retry the
            # settlement on a fresh connection instead of losing the outcome
            # to a ProgrammingError (wallet reconciler also finishes it later).
            flush_with_retry(lambda: settle(job_id, outcome=values["status"]),
                             f"settle {job_id}")
        trace.mark("credit_settled_ms")
        with state_lock:
            stopped.set()
            record = flush_with_retry(
                lambda: jobs.read(job_id, user.pk, verify_sql=False),
                f"record read {job_id}",
            )
            if record and record.get("status") == "running":
                record={**record, **values, "metrics": trace.snapshot(), "revision": record.get("revision", 0) + 1}
                if durable or initial.get("history_saved"):
                    finished_at = timezone.now()
                    persisted = {
                        "status": values["status"],
                        "finished_at": finished_at,
                        "heartbeat_at": finished_at,
                        "encrypted_result": job_store.encode(jobs.public(record)),
                    }
                    flush_with_retry(
                        lambda: SearchRun.objects.filter(pk=job_id, owner=user).update(**persisted),
                        f"result persist {job_id}",
                    )
                trace.mark("result_persisted_ms")
                record["metrics"]=trace.snapshot()
                try:
                    cache.set(key,record,TTL)
                except Exception:
                    if not durable:
                        raise
                journal({"type":"complete","job":jobs.public(record)})
                trace.mark("complete_published_ms")
    def write_draft(event):
        if settings.AI_LAB_STREAM_ANSWER_DRAFTS:
            with state_lock:
                record=jobs.read(job_id,user.pk,verify_sql=False)
                if not record or record.get("status")!="running":
                    raise ProviderError("EXPERIMENT_EXPIRED")
                drafts=record.setdefault("answer_drafts",{})
                index=str(event["part_index"])
                drafts[index]="" if event["type"]=="answer_reset" else drafts.get(index,"")+event["text"]
                cache.set(key,record,TTL)
            journal(event)
    from .draft_buffer import DraftBuffer
    draft_buffer=DraftBuffer(write_draft,interval=settings.AI_LAB_STREAM_FLUSH_SECONDS)
    def stream_event(event):
        check_cancelled()
        if durable and event["type"] in {"answer_delta","answer_reset"} and settings.AI_LAB_STREAM_ANSWER_DRAFTS:
            draft_buffer.add(event)
    try:
        require_search_plan(user)
        progress("starting")
        Thread(target=heartbeat, daemon=True, name="reference-lab-heartbeat").start()
        with trace.activate():
            kwargs={"on_event":stream_event,"check_cancelled":check_cancelled} if durable else {}
            result = answer(payload["question"], payload["model"], payload["sources"], payload["history"],
                            SimpleNamespace(user=user), progress, publish, observe,**kwargs)
            check_cancelled(force=True)
        finish({"status": "complete", "result": result})
    except ProviderError as exc:
        telemetry.log_failure(job_id, exc, stage=last_stage)
        reset_database_connection()
        finish({"status": "failed", "error": {
            "code": exc.code, "provider_status": exc.status,
            "model": getattr(exc, "model", configured_models().get(payload["model"])),
        }})
    except PlatformAPIError as exc:
        telemetry.log_failure(job_id, exc, stage=last_stage)
        reset_database_connection()
        finish({"status": "failed", "error": {"code": exc.code, "details": exc.details}})
    except Exception as exc:
        telemetry.log_failure(job_id, exc, stage=last_stage)
        # SoftTimeLimitExceeded / a cancelled query can leave the connection
        # aborted; finish() must still be able to settle and persist.
        reset_database_connection()
        finish({"status": "failed", "error": {"code": "EXPERIMENT_FAILED"}})
    finally:
        trace.finish("failed")
        telemetry.log_summary(trace)
        stopped.set()
        jobs.release(job_id, user.pk, slot)
        close_old_connections()


class LabStatusView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict)
    def get(self, request):
        response = Response({"enabled": settings.AI_LAB_ENABLED and allowed(request.user), "models": configured_models(),
                             "sources": SOURCES})
        if request.user.is_staff and request.query_params.get("diagnostics") == "1":
            from .release import runtime_profile
            from .evaluation import digest
            try:
                profile=runtime_profile()
                response.data["runtime"] = {"instance": _instance, "profile_digest": digest(profile),
                    "engine":profile.get("engine"),"semantic_ready":profile.get("semantic_ready"),
                    "local_lexical_pilot":profile.get("local_lexical_pilot",False),
                    "capacity": settings.AI_LAB_MAX_CONCURRENT_JOBS,
                    "max_provider_requests": settings.AI_LAB_OUTLINE_MAX_PROVIDER_REQUESTS,
                    "job_cache_backend": settings.CACHES["throttle"]["BACKEND"],
                    "answer_cache_backend": settings.CACHES["ai_lab"]["BACKEND"]}
            except Exception:
                response.data["runtime"] = {"available": False}
        response["Cache-Control"] = "private, no-store"
        return response


class ActiveView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict)
    def get(self, request):
        require_lab(request.user)
        active = jobs.active(request.user.pk)
        if active:
            thread_id = SearchRun.objects.filter(pk=active["job_id"], owner=request.user).values_list(
                "conversation_id", flat=True).first()
            active["conversation_id"] = str(thread_id) if thread_id else None
        response = Response({"active_job": active})
        response["Cache-Control"] = "private, no-store"
        return response


@method_decorator(sensitive_post_parameters(), name="dispatch")
class AskView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=AskSerializer, responses={202: dict})
    def post(self, request):
        require_lab(request.user)
        require_search_plan(request.user)
        serializer = AskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from apps.ai_wallet.services import billing_enabled
        if settings.AI_LAB_SEARCH_ENGINE=="hybrid" or billing_enabled():
            from .runner import submit
            try:
                return submit(request,serializer.validated_data)
            except ProviderError as exc:
                raise PlatformAPIError("زیرساخت جست‌وجو در دسترس نیست.",code=exc.code,status_code=503) from None
        cache, job_id = caches["throttle"], str(uuid4())
        user_lock = f"ai-lab:user:{request.user.pk}"
        now = time.time()
        cache.set(f"ai-lab:job:{job_id}", {"user_id": request.user.pk, "status": "running", "stage": "starting",
            "revision": 0, "findings": [], "findings_limited": False, "workflow": [], "stages_seen": ["starting"],
            "pipeline": "outline-v1", "slot": None, "created_at": now, "heartbeat_at": now, "question": serializer.validated_data["question"],
            "model": serializer.validated_data["model"], "sources": serializer.validated_data["sources"]}, TTL)
        previous = jobs.active(request.user.pk)
        if previous or not cache.add(user_lock, job_id, jobs.LEASE):
            cache.delete(f"ai-lab:job:{job_id}")
            raise PlatformAPIError("جست‌وجوی قبلی هنوز در حال اجراست.", code="AI_LAB_BUSY", status_code=429,
                                   details={"job_id": previous["job_id"]} if previous else {})
        slot = run = None
        try:
            for n in range(max(1, min(settings.AI_LAB_MAX_CONCURRENT_SLOTS, settings.AI_LAB_MAX_CONCURRENT_JOBS))):
                candidate = f"ai-lab:slot:{n}"
                persisted = SearchRun.objects.filter(slot=candidate, status__in=["admitting", "queued", "running"]).first()
                if persisted:
                    live = jobs.read(str(persisted.pk), persisted.owner_id)
                    if live and live.get("status") == "running":
                        continue
                owner = cache.get(candidate)
                if owner:
                    record = cache.get(f"ai-lab:job:{owner}")
                    if record:
                        record = jobs.read(owner, record["user_id"])
                    if not record or record.get("status") != "running":
                        if cache.get(candidate) == owner:
                            cache.delete(candidate)
                if cache.add(candidate, job_id, jobs.LEASE):
                    slot = candidate
                    break
            if slot is None:
                raise PlatformAPIError("ظرفیت جست‌وجوی هم‌زمان پر است؛ کمی بعد تلاش کنید.", code="AI_LAB_BUSY", status_code=429)
            from django.utils import timezone
            quota = f"ai-lab:budget:{request.user.pk}:{timezone.now():%Y%m%d%H}"
            cache.add(quota, 0, 3700)
            if cache.incr(quota) > settings.AI_LAB_HOURLY_LIMIT:
                raise PlatformAPIError("سقف جست‌وجوی ساعتی پر شده است.", code="AI_LAB_LIMIT", status_code=429)
            payload = serializer.validated_data
            try:
                with transaction.atomic():
                    from .runner import resolve_conversation
                    digest = job_store.digest(payload)
                    conversation = resolve_conversation(request, payload)
                    run = SearchRun.objects.create(pk=job_id, owner=request.user, client_id=job_id, conversation=conversation,
                        status="running", slot=slot, started_at=timezone.now(), heartbeat_at=timezone.now(),
                        payload_digest=digest, encrypted_payload=job_store.encode({**payload, "_pipeline": "outline-v1"}))
                    SearchConversation.objects.filter(pk=conversation.pk).update(updated_at=run.created_at)
            except IntegrityError:
                raise PlatformAPIError("جست‌وجوی دیگری در حال پذیرش است.", code="AI_LAB_BUSY", status_code=429) from None
            record = cache.get(f"ai-lab:job:{job_id}")
            cache.set(f"ai-lab:job:{job_id}", {**record, "history_saved": True}, TTL)
            _executor.submit(_run, job_id, request.user, payload, slot)
        except Exception:
            if run is not None:
                SearchRun.objects.filter(pk=job_id, status="running").update(status="failed", finished_at=timezone.now(),
                    encrypted_result=job_store.encode({"status": "failed", "error": {"code": "SEARCH_ADMISSION_FAILED"}}))
            cache.delete(f"ai-lab:job:{job_id}")
            jobs.release(job_id, request.user.pk, slot)
            raise
        response = Response({"job_id": job_id, "conversation_id": str(conversation.pk)}, status=202)
        response["Cache-Control"] = "private, no-store"
        return response


class ResultView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=dict)
    def get(self, request, job_id):
        require_lab(request.user)
        record = jobs.read(str(job_id), request.user.pk)
        if not record:
            raise PlatformAPIError("جست‌وجو پیدا نشد یا منقضی شده است.", code="NOT_FOUND", status_code=404)
        response = Response(jobs.public(record, request.query_params.get("after_revision")))
        response["Cache-Control"] = "private, no-store"
        return response


class SearchHistoryEntrySerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    question = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=["complete", "failed", "unavailable"])
    created_at = serializers.DateTimeField()


class SearchHistorySerializer(serializers.Serializer):
    results = SearchHistoryEntrySerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)


class SearchHistoryPagination(CursorPagination):
    page_size = 20
    ordering = ("-created_at", "-pk")


class SearchHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=SearchHistorySerializer)
    @sensitive_variables()
    def get(self, request):
        require_lab(request.user)
        runs = SearchRun.objects.filter(owner=request.user, status__in=["complete", "failed"]).only(
            "id", "created_at", "status", "encrypted_payload")
        pagination = SearchHistoryPagination()
        results = []
        for run in pagination.paginate_queryset(runs, request, view=self):
            try:
                question = job_store.decode(run.encrypted_payload).get("question", "")
            except ProviderError:
                question = ""
            results.append({"job_id": run.pk, "created_at": run.created_at,
                            "status": run.status if question else "unavailable", "question": question})
        next_link = pagination.get_next_link()
        cursor = parse_qs(urlsplit(next_link).query).get("cursor", [None])[0] if next_link else None
        response = Response(SearchHistorySerializer({"results": results, "next_cursor": cursor}).data)
        response["Cache-Control"] = "private, no-store"
        return response


class ConversationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField(allow_blank=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()
    message_count = serializers.IntegerField()


class ConversationListSerializer(serializers.Serializer):
    results = ConversationSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)


class ConversationTurnSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    question = serializers.CharField(allow_blank=True)
    status = serializers.CharField()
    created_at = serializers.DateTimeField()
    result = serializers.DictField(required=False)
    error = serializers.DictField(required=False)


class ConversationDetailSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField(allow_blank=True)
    turns = ConversationTurnSerializer(many=True)


def _conversation_payload(conversation, message_count=0):
    return {"id": conversation.pk, "title": conversation.title, "created_at": conversation.created_at,
            "updated_at": conversation.updated_at, "message_count": message_count}


class ConversationPagination(CursorPagination):
    page_size = 50
    ordering = ("-updated_at", "-pk")


class ConversationListView(APIView):
    """Chat threads of one account. Each one starts with no memory of another."""
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ConversationListSerializer)
    def get(self, request):
        require_lab(request.user)
        # A thread becomes visible with its first message; one that was
        # created and then refused (quota, plan) is not left as an empty chat.
        conversations = SearchConversation.objects.filter(owner=request.user).annotate(
            message_count=Count("runs")).filter(message_count__gt=0)
        pagination = ConversationPagination()
        page = pagination.paginate_queryset(conversations, request, view=self)
        link = pagination.get_next_link()
        cursor = parse_qs(urlsplit(link).query).get("cursor", [None])[0] if link else None
        response = Response(ConversationListSerializer({"results": [
            _conversation_payload(row, row.message_count) for row in page], "next_cursor": cursor}).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(request=ConversationSerializer, responses=ConversationSerializer)
    def post(self, request):
        require_lab(request.user)
        title = str(request.data.get("title") or "")[:200]
        conversation = SearchConversation.objects.create(owner=request.user, title=title)
        return Response(ConversationSerializer(_conversation_payload(conversation)).data, status=201)


class ConversationDetailView(APIView):
    """The thread's turns, oldest first. Deleting a thread keeps the account's
    search history: its runs stay, only the grouping is removed."""
    permission_classes = [IsAuthenticated]

    def _conversation(self, request, conversation_id):
        conversation = SearchConversation.objects.filter(owner=request.user, pk=conversation_id).first()
        if conversation is None:
            raise PlatformAPIError("گفت‌وگو پیدا نشد.", code="NOT_FOUND", status_code=404)
        return conversation

    @extend_schema(responses=ConversationDetailSerializer)
    @sensitive_variables()
    def get(self, request, conversation_id):
        require_lab(request.user)
        conversation = self._conversation(request, conversation_id)
        turns = []
        for run in conversation.runs.filter(owner=request.user).order_by("created_at", "pk").only(
                "id", "status", "created_at", "encrypted_payload", "encrypted_result"):
            try:
                question = job_store.decode(run.encrypted_payload).get("question", "")
            except ProviderError:
                question = ""
            if not question:
                continue
            saved = {}
            if run.encrypted_result:
                try:
                    saved = job_store.decode(run.encrypted_result)
                except ProviderError:
                    pass
            turn = {"job_id": run.pk, "question": question, "status": run.status, "created_at": run.created_at}
            if isinstance(saved.get("result"), dict) and isinstance(saved["result"].get("parts"), list):
                turn["result"] = saved["result"]
            if isinstance(saved.get("error"), dict):
                turn["error"] = saved["error"]
            turns.append(turn)
        response = Response(ConversationDetailSerializer({
            "id": conversation.pk, "title": conversation.title, "turns": turns}).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(request=ConversationSerializer, responses=ConversationSerializer)
    def patch(self, request, conversation_id):
        require_lab(request.user)
        conversation = self._conversation(request, conversation_id)
        conversation.title = str(request.data.get("title") or "")[:200]
        conversation.save(update_fields=["title", "updated_at"])
        return Response(ConversationSerializer(_conversation_payload(
            conversation, conversation.runs.count())).data)

    def delete(self, request, conversation_id):
        require_lab(request.user)
        self._conversation(request, conversation_id).delete()
        return Response(status=204)
