"""Keep searches with no recorded thread accessible after retiring the history UI."""
from uuid import UUID

from django.db import migrations


def group_unthreaded(apps, schema_editor):
    from apps.ai_lab.job_store import decode
    from apps.ai_lab.provider import ProviderError

    db = schema_editor.connection.alias
    runs = apps.get_model("ai_lab", "SearchRun").objects.using(db)
    threads = apps.get_model("ai_lab", "SearchConversation").objects.using(db)
    for run in runs.filter(conversation_id=None).only(
            "id", "owner_id", "created_at", "encrypted_payload").iterator(chunk_size=500):
        try:
            payload = decode(run.encrypted_payload)
            question = payload.get("question", "")
        except ProviderError:
            continue
        if not isinstance(question, str) or not question.strip():
            continue
        try:
            recorded = UUID(str(payload.get("conversation_id")))
        except (TypeError, ValueError):
            recorded = None
        if recorded and threads.filter(pk=recorded, owner_id=run.owner_id).exists():
            runs.filter(pk=run.pk, conversation_id=None).update(conversation_id=recorded)
            continue
        # No reliable thread ID exists for these searches. Preserve each original
        # question/result pair without inferring relationships from similar text.
        thread = threads.create(owner_id=run.owner_id, title=question[:200])
        threads.filter(pk=thread.pk).update(created_at=run.created_at, updated_at=run.created_at)
        runs.filter(pk=run.pk, conversation_id=None).update(conversation_id=thread.pk)


class Migration(migrations.Migration):
    dependencies = [("ai_lab", "0006_search_conversation")]
    operations = [migrations.RunPython(group_unthreaded, migrations.RunPython.noop)]
