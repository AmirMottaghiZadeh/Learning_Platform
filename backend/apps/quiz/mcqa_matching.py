"""Drug-name matching and ATC classification for the MedMCQA question file.

Deliberately deterministic: no model call, no manual table. Each question is
matched against the ingredient names already in the drug database, and the
matched drugs' ATC L2 codes vote on the chapter the question belongs to.

The rules, in order of how much they are trusted:

- A drug named in the question stem is the subject (weight 3).
- A drug named in the correct option is the subject when the stem has none
  (weight 2) -- the answer is what the question is about.
- Drugs that appear only among the distractors are a weak signal (weight 1);
  they help only when nothing better exists, and they are the noisiest case.
- Ophthalmic/dermatological codes are dropped unless the question is about a
  topical or eye/ear product -- a systemic beta blocker is not an
  ophthalmological just because it also has an S01 code.
- When the codes tie, the more widely represented chapter wins, so a drug
  with one stray code in a big chapter doesn't pull the question there.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

# Salt/ester words stripped from an ingredient name to build an alias, so
# "lithium carbonate" also matches a question that just says "lithium".
SALT_WORDS = frozenset({
    "carbonate", "hydrochloride", "hcl", "sodium", "potassium", "calcium",
    "sulfate", "sulphate", "acetate", "phosphate", "citrate", "maleate",
    "tartrate", "succinate", "fumarate", "mesylate", "besylate", "tosylate",
    "dihydrate", "monohydrate", "hydrate", "hbr", "hydrobromide", "nitrate",
    "chloride", "gluconate", "lactate", "oxide", "hydroxide", "stearate",
    "palmitate", "valerate", "propionate", "dipropionate", "pivalate",
    "xinafoate", "bitartrate", "orotate", "aspartate", "arginine",
    "meglumine", "tromethamine", "disoproxil",
})

TOPICAL_RE = re.compile(r"eye|ophthalm|ocular|topical|ointment|cream|dermal|skin|ear|drop", re.I)

_STEM_WEIGHT = 3
_ANSWER_WEIGHT = 2
_OPTION_WEIGHT = 1


@dataclass(frozen=True)
class MatchResult:
    atc_l2: str
    drug_names: tuple[str, ...]
    match_kind: str  # stem | answer | options | none


def primary_l2_codes(codes: Iterable[str]) -> frozenset[str]:
    """The L2 codes in a drug's own majority ATC section.

    A drug carries codes across several sections for its different
    indications (indomethacin: M01/M02/M04 anti-inflammatory, plus a stray
    C01 and B01). The section holding most of the drug's codes is its
    primary class; the strays are noise for a question about the drug.
    """
    codes = [code for code in codes if code]
    if not codes:
        return frozenset()
    counts = Counter(code[0] for code in codes)
    top = max(counts.values())
    return frozenset(code for code in codes if counts[code[0]] == top)


def _aliases(name: str) -> set[str]:
    base = name.lower().strip()
    aliases = {base}
    words = base.replace(",", " ").split()
    if len(words) > 1:
        stripped = [word for word in words if word not in SALT_WORDS]
        if stripped and len(stripped) < len(words):
            aliases.add(" ".join(stripped))
            aliases.add(stripped[0])
    return {alias for alias in aliases if len(alias) >= 4}


class DrugMatcher:
    """Matches free text against the ingredient names and their ATC codes."""

    def __init__(self, ingredients: Iterable[tuple[str, Iterable[str]]]):
        self._alias_targets: dict[str, list[tuple[str, frozenset[str]]]] = {}
        self._name_codes: dict[str, frozenset[str]] = {}
        for name, codes in ingredients:
            primary = primary_l2_codes(codes)
            if not primary:
                continue
            self._name_codes[name] = primary
            for alias in _aliases(name):
                self._alias_targets.setdefault(alias, []).append((name, primary))

        aliases = sorted(self._alias_targets, key=len, reverse=True)
        self._pattern = None
        if aliases:
            body = "|".join(re.escape(alias).replace(r"\ ", r"\s+") for alias in aliases)
            self._pattern = re.compile(
                r"(?<![a-z0-9])(" + body + r")(?:s)?(?![a-z0-9])", re.I
            )

    def match(self, text: str) -> set[str]:
        """The full ingredient names mentioned in `text`."""
        if not text or self._pattern is None:
            return set()
        names: set[str] = set()
        for found in self._pattern.finditer(text):
            for name, _codes in self._alias_targets.get(found.group(1).lower(), ()):
                names.add(name)
        return names

    def codes_for(self, name: str) -> frozenset[str]:
        return self._name_codes.get(name, frozenset())


def classify_question(
    *,
    question: str,
    options: list[str],
    correct_index: int,
    matcher: DrugMatcher,
    l2_frequency: dict[str, int],
) -> MatchResult:
    """The chapter a question belongs to, and how confidently it was found."""
    stem = matcher.match(question)
    answer = (
        matcher.match(options[correct_index])
        if 0 <= correct_index < len(options)
        else set()
    )
    all_options: set[str] = set()
    for option in options:
        all_options |= matcher.match(option)

    topical = bool(TOPICAL_RE.search(question or ""))
    score: Counter[str] = Counter()
    for drugs, weight in (
        (stem, _STEM_WEIGHT),
        (answer, _ANSWER_WEIGHT),
        (all_options, _OPTION_WEIGHT),
    ):
        for drug in drugs:
            for code in matcher.codes_for(drug):
                if code[0] in "SD" and not topical:
                    continue
                score[code] += weight

    names = tuple(sorted(stem or answer or all_options))
    if not score:
        return MatchResult("", names, "none")

    top = max(score.values())
    candidates = [code for code, points in score.items() if points == top]
    primary = sorted(candidates, key=lambda code: (-l2_frequency.get(code, 0), code))[0]
    kind = "stem" if stem else "answer" if answer else "options"
    return MatchResult(primary, names, kind)
