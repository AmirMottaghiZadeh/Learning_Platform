"""Phase 4 tests: chunk-level fast hybrid retrieval path (flag-gated)."""
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.test import SimpleTestCase, override_settings

from apps.ai_retrieval import fast_retrieval


def _chunk(identifier, source_id, ordinal, text, heading_path=("Dosing",), blocks=None):
    return SimpleNamespace(
        pk=identifier, source_id=source_id, ordinal=ordinal, text=text,
        heading_path=list(heading_path), block_ids=blocks or [str(identifier)],
    )


def _passage(chunk):
    return SimpleNamespace(
        id="P" + str(chunk.block_ids[0]), article_id=chunk.source_id,
        text=chunk.text, title="Reference title", section="Dosing",
        heading_path=tuple(chunk.heading_path), media=[], relations=(), context=(),
    )


class FastPathTests(SimpleTestCase):
    def _retriever(self, rows):
        retriever = SimpleNamespace(
            generation=SimpleNamespace(
                pk="gen-fast", embedding_profile=None, source_generation="source-gen"),
            permitted=lambda source_id: True,
            validate=lambda **kwargs: None,
        )

        def embedded(queries, configuration):
            return ({query: [0.1] * 768 for query in queries}, 1, 0)

        retriever._embed_queries_batched = embedded
        retriever.passages = lambda chosen: [_passage(row) for row in chosen]
        return retriever

    def test_fusion_orders_by_rrf_and_stores_fast_audit(self):
        a = _chunk(uuid.uuid4(), "10", 1, "Alpha")
        b = _chunk(uuid.uuid4(), "10", 2, "Beta")
        c = _chunk(uuid.uuid4(), "10", 3, "Gamma")
        rows = [a, b, c]
        retriever = self._retriever(rows)
        vectors = {a.pk: 0.9, b.pk: 0.8, c.pk: 0.5}
        with patch.object(fast_retrieval.embeddings, "profile", return_value={"id": "p", "dimensions": 768}), \
                patch.object(fast_retrieval, "_vector_rankings", return_value=({"q": [a.pk, b.pk]}, vectors)), \
                patch.object(fast_retrieval, "_lexical_rankings", return_value=({"q": [b.pk, c.pk]}, False)), \
                patch.object(fast_retrieval, "_widen_rows", side_effect=lambda gen, r, n, m: list(r)), \
                patch.object(fast_retrieval, "SearchChunk", SimpleNamespace(
                    objects=SimpleNamespace(filter=lambda *args, **kwargs: rows))):
            passages, audit = fast_retrieval.search_fast(retriever, ["q"], question="q")
        self.assertEqual(audit["engine"], fast_retrieval.FAST_ENGINE)
        self.assertTrue(audit["fast_path"])
        self.assertEqual(audit["selected_chunks"], 3)
        self.assertEqual([p.text for p in passages], ["Beta", "Alpha", "Gamma"])
        self.assertEqual(audit["fast"]["queries"], ["q"])
        self.assertEqual(audit["fast"]["vector_hits"]["q"], 2)
        self.assertEqual(audit["lexical_timeout"], False)
        self.assertEqual(audit["source_context"]["regimen_drugs"], [])
        self.assertEqual(len(audit["subtree_passage_ids"]), 3)
        self.assertEqual(audit["vector_scores"]["P" + str(b.block_ids[0])], 0.8)
        self.assertTrue(all(0 < score <= 1 for score in audit["hierarchy"]["paragraph_scores"].values()))

    @override_settings(AI_LAB_FAST_TOP_K=1, AI_LAB_FAST_MAX_CHUNKS=1, AI_LAB_FAST_WIDEN_NEIGHBORS=0)
    def test_top_k_and_max_chunks_cap_selected_rows(self):
        a = _chunk(uuid.uuid4(), "10", 1, "Alpha")
        b = _chunk(uuid.uuid4(), "10", 2, "Beta")
        rows = [a, b]
        retriever = self._retriever(rows)
        with patch.object(fast_retrieval.embeddings, "profile", return_value={"id": "p", "dimensions": 768}), \
                patch.object(fast_retrieval, "_vector_rankings", return_value=({"q": [a.pk]}, {a.pk: 0.9})), \
                patch.object(fast_retrieval, "_lexical_rankings", return_value=({"q": [b.pk]}, False)), \
                patch.object(fast_retrieval, "_widen_rows", side_effect=lambda gen, r, n, m: list(r)), \
                patch.object(fast_retrieval, "SearchChunk", SimpleNamespace(
                    objects=SimpleNamespace(filter=lambda *args, **kwargs: rows))):
            passages, audit = fast_retrieval.search_fast(retriever, ["q"], question="q")
        self.assertEqual(len(passages), 1)
        self.assertEqual(audit["selected_chunks"], 1)
        self.assertEqual(audit["fast"]["top_k"], 1)

    def test_empty_passages_returns_empty_for_caller_fallback(self):
        chunk = _chunk(uuid.uuid4(), "10", 1, "Alpha")
        retriever = self._retriever([chunk])
        retriever.passages = lambda chosen: []
        with patch.object(fast_retrieval.embeddings, "profile", return_value={"id": "p", "dimensions": 768}), \
                patch.object(fast_retrieval, "_vector_rankings", return_value=({"q": [chunk.pk]}, {chunk.pk: 0.9})), \
                patch.object(fast_retrieval, "_lexical_rankings", return_value=({"q": []}, True)), \
                patch.object(fast_retrieval, "_widen_rows", side_effect=lambda gen, r, n, m: list(r)), \
                patch.object(fast_retrieval, "SearchChunk", SimpleNamespace(
                    objects=SimpleNamespace(filter=lambda *args, **kwargs: [chunk]))):
            passages, audit = fast_retrieval.search_fast(retriever, ["q"], question="q")
        self.assertEqual(passages, [])
        self.assertEqual(audit["selected_passages"], 0)

    def test_fast_path_is_off_by_default(self):
        from django.conf import settings
        self.assertFalse(settings.AI_LAB_FAST_PATH_ENABLED)


class FastAgentIntegrationTests(SimpleTestCase):
    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_TAG_SCOPED_SEARCH=False,
                       AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1, AI_LAB_RERANK_ENABLED=True)
    def test_agent_uses_fast_path_and_skips_rerank(self):
        from unittest.mock import MagicMock
        from apps.ai_lab import hybrid_agent as agent
        from apps.ai_lab.test_hybrid_agent import reference, tool
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        audit = {
            "engine": "hybrid_fast", "fast_path": True,
            "vector_scores": {"P1": 0.9},
            "hierarchy": {"paragraph_scores": {"P1": 0.9}},
            "subtree_passage_ids": ["P1"], "subtree_table_ids": [],
            "source_context": {},
        }
        messages = [tool(intent="general"),
                    {"role": "assistant", "content": "پاسخ فارسی مستند. [P1]"}]
        with patch.object(fast_retrieval, "search_fast",
                          return_value=([reference(1)], audit)) as fast, \
                patch.object(agent, "stream_chat",
                             side_effect=[(message, {}) for message in messages]), \
                patch.object(agent.reranker, "rerank_passages") as rerank:
            result = agent.answer_hybrid("پاسخ چیست؟", [], None, retriever=retriever)
        self.assertEqual(fast.call_count, 1)
        retriever.search.assert_not_called()
        rerank.assert_not_called()
        self.assertEqual(result["parts"][0]["status"], "answered")
