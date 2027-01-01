"""A question owns one root selection; follow-up retrieval never resets it."""
from dataclasses import dataclass, field

from apps.ai_lab.provider import ProviderError


@dataclass
class SourceScope:
    roots: tuple = ()
    related: dict = field(default_factory=dict)
    established: bool = False
    initial_fallback: bool = False
    rebound: bool = False
    rebind_reason: str = ""
    replaced: tuple = ()
    # Pinned scopes come from an explicit user boundary (an article started in
    # the reader): retrieval stays inside them and never falls back globally.
    pinned: bool = False

    @property
    def ids(self):
        return (*self.roots, *self.related)

    def bind(self, identifiers, *, fallback=False, pinned=False):
        if self.established:
            # A code-carrying error so a failure is named in telemetry instead
            # of arriving as an anonymous ValueError.
            raise ProviderError("SOURCE_SCOPE_ALREADY_BOUND")
        self.roots = tuple(dict.fromkeys(str(i) for i in identifiers))
        self.initial_fallback = fallback
        self.pinned = pinned
        self.established = True

    def rebind(self, identifiers, *, reason="", fallback=True):
        """Replace a wrong root set exactly once; a question may still recover.

        A single monograph chosen for a drug-disease/interaction question, or a
        tag whose article does not contain the subject, must not make every
        later retrieval impossible.  One retry is enough to recover a wrong
        root without turning a miss into an unbounded search.
        """
        if self.pinned:
            raise ProviderError("SOURCE_SCOPE_PINNED")
        if not self.established or self.rebound:
            raise ProviderError("SOURCE_SCOPE_CANNOT_REBIND")
        self.replaced = self.roots
        self.roots = tuple(dict.fromkeys(str(i) for i in identifiers))
        self.related.clear()
        self.initial_fallback = fallback
        self.rebound = True
        self.rebind_reason = reason

    def follow(self, parent, target, *, limit, kind="source_link"):
        parent, target = str(parent), str(target)
        if self.pinned:
            # A pinned scope is the user's article, its links and its related
            # topics: discovery inside retrieval may reuse those roots but
            # never widen the boundary.
            return target in self.ids
        if parent not in self.ids:
            return False
        if target in self.ids:
            return True
        if len(self.related) >= limit:
            return False
        self.related[target] = {"parent": parent, "kind": kind}
        return True

    def audit(self):
        return {"roots": list(self.roots), "related": dict(self.related),
                "initial_fallback": self.initial_fallback, "rebound": self.rebound,
                "rebind_reason": self.rebind_reason, "replaced_roots": list(self.replaced),
                "pinned": self.pinned, "global_followup_searches": 0}
