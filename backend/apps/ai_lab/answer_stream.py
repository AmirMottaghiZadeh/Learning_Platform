"""Incremental, citation-resolved answer streaming.

The writer streams raw Persian text with ``[P#]`` markers. Showing that raw
text left the reader without usable citations until the whole answer finished.
This module buffers the stream, cuts it at the same block boundaries the final
answer uses (paragraphs, bullets, headings), resolves each completed block's
citations against the current evidence and emits structured ``answer_block``
events while the remaining text still streams as ``answer_delta``.
"""


class AnswerBlockStream:
    """Turn raw writer deltas into complete, cited answer blocks."""

    def __init__(self, passages, on_event, *, part_index=0):
        self.passages = list(passages or ())
        self.on_event = on_event
        self.part_index = part_index
        self.buffer = ""
        self.block_index = 0

    def reset(self, passages=None):
        self.buffer = ""
        self.block_index = 0
        if passages is not None:
            self.passages = list(passages)

    def feed(self, text):
        if not text:
            return
        self.on_event({"type": "answer_delta", "part_index": self.part_index, "text": text})
        self.buffer += text
        self._drain()

    def flush(self):
        if not self.buffer.strip():
            self.buffer = ""
            return
        text, self.buffer = self.buffer, ""
        self._emit(text)

    def _drain(self):
        from . import hybrid_agent as agent

        matches = list(agent._BLOCK_SPLIT.finditer(self.buffer))
        if not matches:
            return
        boundary = matches[-1].end()
        if boundary <= 0:
            return
        complete, self.buffer = self.buffer[:boundary], self.buffer[boundary:]
        self._emit(complete)

    def _emit(self, text):
        from . import hybrid_agent as agent

        claims, _uncited = agent._claims(text, self.passages)
        by_id = {passage.id: passage for passage in self.passages}
        for claim in claims:
            source_ids = [identifier for identifier in claim.get("source_ids", ())
                          if identifier in by_id]
            block = {"text_fa": claim["text"], "source_ids": source_ids}
            if claim.get("quotes"):
                block["quotes"] = list(claim["quotes"])
            citations = [agent._citation(by_id[identifier]) for identifier in source_ids]
            self.on_event({
                "type": "answer_block", "part_index": self.part_index,
                "block_index": self.block_index, "block": block,
                "citations": citations,
            })
            self.block_index += 1
