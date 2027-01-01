"""Bounded, lexical retrieval for AI search only. No embeddings or clinical answers."""
from dataclasses import dataclass
from functools import lru_cache, reduce
import operator
import re

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db import connection
from django.db.models import F, Window
from django.db.models.functions import RowNumber

LEXICAL_VERSION = 4
MAX_TERMS = 24
MAX_LEXICAL_HITS = 96
MAX_RANKED_SECTIONS = 16
MAX_RANKED_PASSAGES = 18
MAX_PASSAGE_CHARACTERS = 24000
MAX_REGIMEN_HITS = 24
REGIMEN_HEADING = r"dos(?:e|es|ing|age)|administration|regimen|application|frequency|duration"
# Exact drug-dose pattern: excludes lab targets (mg/dL, g/dL, mmol/L),
# renal rates (mL/min, mL/min/1.73 m2), concentrations (mg/mL, units/mL, g/L)
# and percentages (HbA1c %, TIR %), while allowing weight-based dosing
# (units/kg/day, units/kg per day, mg/kg/dose).
DOSE_NUMBER_PATTERN = (
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|µg|μg|micrograms?|milligrams?|grams?|g|mL|mEq|IU|units?)\b"
    r"(?!\s*/\s*(?:dL|L|mL|min|1\.73|mm\^?3)\b)"
)
REGIMEN_NUMBER = DOSE_NUMBER_PATTERN
REGIMEN_SCHEDULE = (
    r"\b(?:once|twice|three times|four times) (?:a |per )?(?:daily|day|week)|"
    r"\bevery \d+ hours?\b|\b(?:per\s*(?:day|week|dose)|/\s*(?:day|wk|dose|kg\s*/\s*day|kg\s+per\s+day))\b|"
    r"\b(?:oral|topical|intravenous|intramuscular|subcutaneous)\b"
)
INITIAL_THERAPY = r"\b(?:first[- ‐‑–]line|initial (?:treatment|therapy|management|choice|pharmacotherap\w*|(?:drug|medication) selection)|(?:DMARD|treatment|therapy)[- ‐‑–]na[iï]ve|treatment of choice)\b"
LATER_THERAPY = r"\b(?:(?:second|third|fourth|later)[- ‐‑–]line|subsequent (?:therapy|treatment)|refractory|(?:treatment|drug)[- ‐‑–]resistant|inadequate response|(?:failure|failed) (?:of |to |with )?(?:first[- ‐‑–]line|initial|prior|previous|treatment|therapy))\b"
# Persian later-line, refractory and maintenance wording. These phrases are
# complementary to initial therapy, never a negation of it: when present they
# add useful branches (second-line options, maintenance, after failure) to the
# answer and must never filter later-line sections or paragraphs out.
COMPLEMENTARY_THERAPY = (
    LATER_THERAPY
    + r"|خط\s*(?:اول\s*(?:و|,|،)\s*)?(?:دوم|سوم|چهارم|بعدی|[۲۳۴234])(?:ش|اش)?\s*(?:درمان|دارو|خط)?"
    r"|(?:درمان|دارو(?:\s*درمانی)?|رژیم)\s*(?:خط\s*)?(?:دوم|سوم|چهارم|بعدی|[۲۳۴234])"
    r"|(?:درمان|دارو(?:ی)?)\s*نگهدارنده|(?:maintenance)\s+(?:therapy|treatment|regimen)"
    r"|مقاوم(?:\s*به\s*(?:درمان|دارو))?|عدم\s*پاسخ|بی\s*پاسخ|شکست\s*(?:درمان|دارویی)?"
)
STOP_WORDS = frozenset("a an and are as at be by for from in is it of on or the to with what which how information drug patient adult children treatment management".split())

# Diagnostic uncertainty/confirmation words qualify a condition; they are not
# part of the condition name a title or paragraph must contain. Keeping them in
# a condition core (e.g. "suspected bacterial meningitis") made every real
# meningitis title fail the condition gate and let titles sharing only
# "bacterial" or "suspected" (such as bacterial vaginosis or suspected sepsis)
# enter the scope. The profile status ("possible"/"reported") carries the
# uncertainty separately.
SUSPICION_QUALIFIERS = frozenset({
    "suspected", "suspect", "suspicion", "suspicious", "possible", "possibly",
    "probable", "probably", "likely", "presumed", "presumptive", "confirmed",
    "unconfirmed", "potential", "rule", "ruled", "ruling", "out",
})
_SUSPICION_EN = re.compile(
    r"\b(?:rule\s*out|ruled\s*out|ruling\s*out|suspected|suspicious(?:\s+for)?|suspect|"
    r"suspicion|possible|possibly|probable|probably|likely|presumed|presumptive|"
    r"confirmed|unconfirmed|potential)\b", re.I)
_SUSPICION_FA = re.compile(
    r"(?:شک\s+به|مشکوک\s+به|مشکوک|مظنون\s+به|احتمالاً?|احتمالی)")


def strip_suspicion_qualifiers(text):
    """Remove suspicion/confirmation wording from a condition label.

    Returns the compacted label; if nothing remains the original is returned
    so a weird one-word input is never turned into an empty condition.
    """
    value = " ".join(str(text or "").split())
    if not value:
        return ""
    cleaned = _SUSPICION_EN.sub(" ", value)
    cleaned = _SUSPICION_FA.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split()).strip(" ,;:-")
    return cleaned or value

# Retrieval hints only: they never constitute an answer or a medical assertion.
INTENTS = {
    "adverse_effects": (r"عارض|عوارض|adverse|side.effect", r"significant adverse|adverse reactions?|side effects?|boxed warnings?|warnings|precautions"),
    "renal_dose": (r"کلیوی|کلیه|renal|kidney", r"renal|kidney|hemodialysis|haemodialysis"),
    "pregnancy": (r"بارداری|باردار|شیرده|pregnan|lactation|breastfeed", r"pregnan|lactation|breastfeed|reproductive"),
    "contraindications": (r"منع مصرف|contraindicat", r"contraindicat|warnings|precautions"),
    "mechanism": (r"مکانیسم|سازوکار|mechanism", r"mechanism|pharmacology|pharmacodynamics"),
    "indications": (r"موارد مصرف|اندیکاسیون|indications?", r"\buse:|\buses\b|\bindications?\b|\bapproved\b"),
    "monitoring": (r"پایش|پیگیری|monitor|follow.up", r"monitor|follow.up|assess.*response"),
    "dose": (r"دوز|مقدار مصرف|dosing|dosage|\bdose\b", r"dosing|dosage|administration|\bdose\b"),
    "comparison": (r"تفاوت|مقایسه|comparison|compare|versus", r"comparison|comparative|compared (?:with|to)|versus|\bvs\b|better than|superior to|more effective|less effective|preferred over|selection|choosing"),
    "prevention": (r"پیشگیری|prevent", r"prevent|prophylaxis"),
    "drug_therapy": (r"دارودرمانی|دارو درمانی|درمان دارویی|drug therapy|pharmacotherap", r"pharmacologic|pharmacotherap|drug therapy|medication|drug treatment"),
    "treatment": (r"درمان|treat|management|therapy", r"treatment|management|therapy|therapies|recommendations|suggested approach"),
    "diagnosis": (r"تشخیص|diagnos|evaluation", r"diagnos|evaluation|clinical manifestations|differential"),
    "differential": (r"تشخیص افتراقی|differential", r"differential|diagnos|clinical manifestations|evaluation"),
    "interaction": (r"تداخل|interact", r"interactions?|concurrent|concomitant|coadministration"),
    "emergency_care": (r"پیش.?بیمارستان|احیا|کمک.?های اولیه|prehospital|resuscitation|first aid",
                       r"initial (?:approach|assessment|management)|immediate|emergency|prehospital|resuscitation|basic life support|cardiac arrest|unresponsive|airway"),
    "general": (r"(?!)", r"summary|overview"),
}
_INTENT_PATTERNS = {name: re.compile(pattern[1]) for name, pattern in INTENTS.items()}
HINTS = {
    "adverse_effects": "adverse reactions side effects warnings precautions",
    "renal_dose": "renal impairment kidney dialysis dosing",
    "pregnancy": "pregnancy breastfeeding lactation",
    "contraindications": "contraindications warnings precautions",
    "mechanism": "mechanism pharmacology",
    "indications": "indications approved uses",
    "monitoring": "monitoring follow up response",
    "dose": "dosing dosage administration",
    "comparison": "comparison versus selection",
    "prevention": "prevention prophylaxis",
    "drug_therapy": "pharmacologic pharmacotherapy medication drug therapy",
    "treatment": "treatment therapy management recommendations",
    "diagnosis": "diagnosis evaluation differential",
    "differential": "differential diagnosis evaluation clinical manifestations",
    "interaction": "drug interactions contraindications precautions management",
    "emergency_care": "prehospital initial management resuscitation basic life support emergency",
    "general": "",
}
INITIAL_LOOKUP = "initial treatment first-line therapy"


_TOKEN = re.compile(r"[a-z][a-z0-9]{1,39}|[؀-ۿ]{2,40}")
_PERSIAN_STOP = frozenset("از در به با بر برای که این آن و یا چه چیست چگونه کدام آیا را می شود شده است بود هستند کرد کند".split())

# A question that asks for the complete set rather than one item. The evidence
# selector must not cap such a section to a handful of highest-scoring rows.
ENUMERATION = re.compile(
    r"(?:تمام|تمامی|همه|همگی|فهرست|لیست|کامل)(?=\s|$|[،؟?:.])|"
    r"\b(?:all|every|each|list|enumerate|complete|full|entire)\b", re.I)


def enumerative(question="", query="", profile=None):
    text = " ".join(filter(None, [question or "", query or "", (profile or {}).get("focus", "")]))
    return bool(ENUMERATION.search(text))


def tokens(text):
    """Bilingual tokens; English still gets priority wherever a budget applies.

    Persian used to disappear here while the alias catalog and FTS are English,
    so a Persian question reached the scorer as an empty list.  The canonical
    English terms are added by ``persian.augment``; keeping Persian tokens lets
    the bilingual intent/evidence rules see the original wording.
    """
    return [token for token in _TOKEN.findall(text.lower()) if token not in _PERSIAN_STOP]


def latin_tokens(text):
    """Tokens that the English source vocabulary can actually match."""
    return [token for token in tokens(text) if token.isascii()]


@dataclass(frozen=True)
class SearchContext:
    intents: tuple
    terms: tuple
    concepts: tuple
    aspects: tuple = ()
    lookup_kind: str = "topic"
    audience: str = "general"
    broad_treatment: bool = False
    first_line_regimen: bool = False
    first_line_preference: bool = False
    constraints: tuple = ()
    therapy_entities: tuple = ()


CONTEXT_SYNONYMS = {
    "pregnancy": ("pregnancy", "pregnant", "pregestational", "gestational", "antenatal", "obstetric",
                  "maternal", "preconception", "conception", "preeclampsia", "eclampsia"),
    "renal": ("renal", "kidney", "nephro", "dialysis"),
    "pediatric": ("pediatric", "paediatric", "children", "child", "infant", "neonate", "adolescent"),
    "lactation": ("lactation", "breastfeeding", "nursing"),
    "liver": ("liver", "hepatic"),
    "dialysis": ("dialysis", "hemodialysis", "haemodialysis", "peritoneal"),
    "obesity": ("obesity", "obese", "overweight", "bariatric"),
    "postpartum": ("postpartum", "postnatal", "after delivery"),
}
_CONTEXT_ALIASES = {alias: canonical for canonical, aliases in CONTEXT_SYNONYMS.items() for alias in aliases}


def scope_words(text):
    """Comparable retrieval words for an explicit qualifier, never clinical evidence."""
    text = re.sub(r"\b(?:non[- ]?|not )pregnant\b", "nonpregnant", text, flags=re.I)
    text = re.sub(r"\bpregnan(?:t|cy|cies)\b", "pregnancy", text, flags=re.I)
    return frozenset(latin_tokens(text)) - STOP_WORDS - {"during", "patients", "women", "route"}


def context_words(text):
    """Scope words plus the source's population synonyms (pregestational/antenatal → pregnancy)."""
    # Expand synonyms before STOP_WORDS removes words such as "children",
    # which is both a stop word and the source's pediatric synonym.
    text = re.sub(r"\b(?:non[- ]?|not )pregnant\b", "nonpregnant", text, flags=re.I)
    text = re.sub(r"\bpregnan(?:t|cy|cies)\b", "pregnancy", text, flags=re.I)
    raw = frozenset(latin_tokens(text))
    synonyms = {_CONTEXT_ALIASES[word] for word in raw if word in _CONTEXT_ALIASES}
    return frozenset((raw - STOP_WORDS - {"during", "patients", "women", "route"}) | synonyms)


def context_categories(text):
    """Canonical context categories named in a phrase (pregnancy, renal, …)."""
    return frozenset(word for word in context_words(text) if word in CONTEXT_SYNONYMS)


def therapy_title_fit(title, context):
    if not context.therapy_entities:
        return 0.0
    terms = context_words(title)
    if not any(group <= terms for group in context.therapy_entities):
        return 0.0
    requested = set(context.terms).union(*context.therapy_entities, *context.constraints)
    common = {"adults", "therapy", "pharmacotherapy", "approach", "overview", "treatment"}
    return 1 - len(terms - requested - common) / max(1, len(terms))


def matching_constraints(text, context):
    if not context.constraints:
        return frozenset()
    words = context_words(text)
    return frozenset(group for group in context.constraints if group <= words)


def _normalized_question(question):
    return re.sub(r"[\u200c\u200d\u0640]", " ", question or "").replace("ي", "ی").replace("ك", "ک")


def first_line_treatment(question):
    text = _normalized_question(question)
    return bool(re.search(
        r"خط\s*(?:اول|۱|1)(?:ش|اش)?\s*(?:درمان|دارو)"
        r"|(?:درمان(?:\s*دارویی)?|دارو\s*درمانی(?:\s*ها[یی])?|دارو(?:ی|های)?)"
        r"\s*(?:انتخابی\s*)?(?:خط\s*)?(?:اولیه|اول|۱|1)(?:\s*(?:ش|اش))?(?=\b|$)"
        r"|\bfirst[- ‐‑–]+line\b", text, re.I))


def later_line_treatment(question):
    """Later-line, refractory or maintenance wording in a question.

    Complementary, not negative: these phrases describe treatment branches
    that enrich the answer when the source documents them.
    """
    return bool(re.search(COMPLEMENTARY_THERAPY, _normalized_question(question), re.I))


def therapy_question(question):
    return first_line_treatment(question) or later_line_treatment(question)


def regimen_evidence(profile):
    """Whether dose/regimen evidence should be gathered for this question.

    Distinct from ``regimen_requested``: a first-line drug-therapy question
    ("دارودرمانی اولیهٔ ...") must still fetch the starting regimen from the
    source, yet a missing dose does not make the answer partial. The planner
    profile carries that decision in ``regimen_evidence`` after for_question
    strips the strict dosing objective.
    """
    return bool(profile and (profile.get("regimen_requested") or profile.get("regimen_evidence")))


def treatment_selection_without_regimen(question):
    """A first-line/later-line selection question that does not ask for dosing.

    The absence of a dosing word must not drop the recommended drug from a
    selection answer, and later-line/maintenance wording is treated exactly like
    first-line wording here instead of being excluded.
    """
    return therapy_question(question) and not re.search(
        INTENTS["dose"][0] + r"|رژیم|مقدار|راه مصرف|مسیر تجویز|نحوه[ٔ‌ی\s]*مصرف|مدت درمان|دفعات مصرف|regimen|titration|frequency|duration|route",
        question, re.I)


# Backwards-compatible name; now covers later-line/complementary wording too.
def first_line_without_regimen(question):
    return treatment_selection_without_regimen(question)


def initial_match(path, text=""):
    # Neutral (0) for later-line/refractory headings: they remain eligible and
    # are ranked on their own merit instead of being demoted below unrelated text.
    if re.search(INITIAL_THERAPY, " > ".join(path), re.I):
        return 2
    # Cheap reject before splitting long paragraphs; a phrase that cannot match
    # the complete text cannot match any single sentence either.
    if not text or not re.search(INITIAL_THERAPY, text, re.I):
        return 0
    return int(any(re.search(INITIAL_THERAPY, sentence, re.I)
                   for sentence in re.split(r"(?<=[.!?])\s+", text)))


def regimen_score(text, heading=""):
    # Retrieval cues only, never a claim that this dose belongs to a recommended drug.
    return (4 if re.search(REGIMEN_NUMBER, text, re.I) else 0) + (2 if re.search(REGIMEN_SCHEDULE, text, re.I) else 0) + (1 if re.search(REGIMEN_HEADING, heading, re.I) else 0)


def search_context(question, queries=(), *, lookup_kind="topic", audience="general", intent="general", keywords=(), question_profile=None):
    # A case's historical therapy or renal disease does not change a diagnostic
    # question into a dosing request. Typed goals replace incidental regex hits.
    if question_profile:
        detected = list(question_profile["objectives"])
        first_line = first_line_treatment(question) and bool(
            {"treatment", "drug_therapy", "dose", "renal_dose", "general"} & set(detected))
        from .question_profile import keywords as profile_keywords
        keywords = profile_keywords(question_profile, keywords)
    else:
        first_line = first_line_treatment(question)
        detected = [name for name, (pattern, _) in INTENTS.items() if re.search(pattern, question, re.I)]
    if first_line and "treatment" not in detected:
        detected.append("treatment")
    if intent in INTENTS and intent != "general" and intent not in detected:
        detected.insert(0, intent)
    detected = detected or ["general"]
    # Preserve explicit question terms before retrieval hints. Bound every input.
    concepts = list(dict.fromkeys(word for phrase in queries[:2] for word in latin_tokens(phrase) if word not in STOP_WORDS))[:12]
    aspects = tuple(dict.fromkeys(word for phrase in keywords[:8] for word in latin_tokens(phrase)
                                 if word not in STOP_WORDS and word not in concepts))[:12]
    words = concepts + [word for phrase in keywords[:8] for word in latin_tokens(phrase)] + latin_tokens(question)
    words += [word for name in detected for word in tokens(HINTS[name])]
    if first_line:
        words += tokens("dose dosing dosage administration regimen frequency duration")
    terms = tuple(dict.fromkeys(word for word in words if word not in STOP_WORDS))[:MAX_TERMS]
    specific_scope = re.search(r"موضعی|سیستمیک|شدید|خفیف|مقاوم|شکست|باردار|کلیوی|کلیه|حساسیت|آلرژی|topical|systemic|severe|mild|refractory|failure|pregnan|renal|allerg", question, re.I)
    broad = lookup_kind == "topic" and bool({"treatment", "drug_therapy"} & set(detected)) and not specific_scope
    if question_profile and not regimen_evidence(question_profile):
        broad = False
    groups = [context_words(term) for term in (question_profile or {}).get("constraints", [])]
    # The planner may express the population in its query instead of a separate constraint.
    population = context_words(" ".join(queries)) & {"pregnancy", "nonpregnant"}
    groups.extend(frozenset([word]) for word in sorted(population))
    constraints = tuple(dict.fromkeys(group for group in groups if group))
    therapy_entities = ()
    if (question_profile and lookup_kind == "topic" and {"drug_therapy", "treatment"} & set(detected)
            and question_profile["kind"] in {"disease_question", "clinical_scenario"}):
        therapy_entities = tuple(group for condition in question_profile.get("conditions", [])
                                 if condition["status"] == "reported" and (group := context_words(condition["name"])))
    return SearchContext(tuple(detected), terms, tuple(concepts), aspects, lookup_kind, audience, broad, first_line,
                         first_line, constraints, therapy_entities)


@lru_cache(maxsize=64)
def _context_term_sets(context):
    """Precomputed context term sets shared by every paragraph/heading score."""
    return (
        frozenset(set(context.terms) | clinical_terms(" ".join(context.terms))),
        frozenset(set(context.concepts) | clinical_terms(" ".join(context.concepts))),
        frozenset(set(context.aspects) | clinical_terms(" ".join(context.aspects))),
    )


def heading_score(heading, path, context):
    own, ancestors = heading.lower(), " ".join(path[:-1]).lower()
    own_words = tokens(own)
    own_terms = set(own_words) | clinical_terms(own, own_words)
    ancestor_words = tokens(ancestors)
    ancestor_terms = set(ancestor_words) | clinical_terms(ancestors, ancestor_words)
    context_terms, _concept_terms_set, aspect_terms = _context_term_sets(context)
    score = 0.0
    for intent in context.intents:
        pattern = _INTENT_PATTERNS.get(intent)
        if pattern is None:
            continue
        if pattern.search(own):
            score += 12
        elif pattern.search(ancestors):
            score += 6
    score += min(6, len(own_terms & context_terms))
    score += min(3, len(ancestor_terms & context_terms)) * .5
    # A specifically requested aspect (e.g. "test of cure") must outrank the
    # incidental word "treatment" in "after treatment". These are query hints,
    # never terms derived from expected sources or a guessed clinical answer.
    score += min(12, 4 * len(own_terms & aspect_terms))
    score += min(6, 2 * len(ancestor_terms & aspect_terms))
    if "adverse_effects" in context.intents and set(context.aspects) & {"important", "major", "serious", "significant"}:
        # Match the explicitly requested importance qualifier. A long general
        # frequency list must not displace the source's significant-reactions
        # section solely because it repeats the drug name more often.
        if "significant" in own and "adverse" in own:
            score += 8
        elif "significant" in ancestors and "adverse" in ancestors:
            score += 4
    if re.search(r"summary|recommendations|suggested approach", own):
        score += 2
    if context.first_line_regimen:
        line = initial_match(path or (heading,))
        if line > 0:
            score += 24 if re.search(INITIAL_THERAPY, own, re.I) else 14
        elif re.search(r"summary|recommendations|suggested approach", own):
            score += 6
        if re.search(REGIMEN_HEADING, own):
            score += 10
        elif re.search(REGIMEN_HEADING, ancestors):
            score += 5
    return score


def text_score(text, context, *, initial=None):
    words_list = tokens(text)
    words = set(words_list) | clinical_terms(text, words_list)
    context_terms, concept_terms_set, aspect_terms = _context_term_sets(context)
    # Saturating term coverage, not length or repeated keyword frequency.
    score = (len(words & context_terms) + min(3, len(words & concept_terms_set))
             + min(8, 2 * len(words & aspect_terms)))
    if (context.broad_treatment or context.first_line_regimen) and re.search(r"\bwe (?:suggest|recommend)\b|\b(?:initial|first.line) (?:treatment|therapy)\b", text, re.I):
        # An explicit recommendation outranks repeated background keywords.
        score += 12
    if context.first_line_regimen:
        score += 12 * (initial_match((), text) if initial is None else initial)
        if "dose" in context.intents or "renal_dose" in context.intents:
            score += regimen_score(text)
    return score


def rank_topics(articles, context):
    """Stable reorder of the canonical tagged candidates; never invent/drop IDs."""
    if context is None:
        return articles

    def score(article):
        title = article["title"].lower()
        pediatric = bool(re.search(r"\bpediatric|\bpaediatric|\bchildren|\binfants?\b", title))
        adult = bool(re.search(r"\badults?\b", title))
        patient = bool(re.search(r"\bpatient\b", title))
        drug = "drug information" in title
        # Explicit monograph/audience priorities remain stronger than text overlap.
        priority = 0
        if context.lookup_kind == "drug":
            if context.audience == "patient":
                priority = 5 if patient else 4 if drug and not pediatric else 1
            elif context.audience == "pediatric":
                priority = 5 if drug and pediatric else 4 if drug and not patient else 3 if patient else 1
            else:
                priority = 5 if drug and not patient and not pediatric else 4 if patient else 3 if adult else 1
        elif context.audience == "patient":
            priority = 3 if patient else 0
        elif context.audience == "pediatric":
            priority = 3 if pediatric else -3 if adult else 0
        elif context.audience == "adult":
            priority = -3 if pediatric else 2 if adult else 0
        relevance = heading_score(title, [], context)
        relevance += min(6, len(set(tokens(title)) & set(context.concepts)))
        if context.broad_treatment and re.search(r"overview of management|approach to (?:the )?(?:management|treatment)|initial management|initial treatment", title):
            relevance += 18
        return (-priority, -relevance)
    return sorted(articles, key=score)


def rank_memory_sections(sections, context, audit):
    """Equivalent bounded fallback when the prepared generation is unavailable."""
    ranked = []
    for section in sections:
        passages = sorted(section["passages"], key=lambda p: -text_score(p.text, context))
        strength = heading_score(section["heading"], section.get("heading_path", []), context)
        strength += min(6, max((text_score(p.text, context) for p in passages), default=0))
        ranked.append((strength, {**section, "passages": passages}))
    ranked.sort(key=lambda pair: -pair[0])
    if len(ranked) > MAX_RANKED_SECTIONS:
        audit["limited"] = True
    audit.update(lexical_engine="memory", lexical_version=LEXICAL_VERSION,
                 lexical_candidate_sections=len(ranked))
    return [section for _, section in ranked[:MAX_RANKED_SECTIONS]]


def _query(context):
    terms = [term for term in context.terms if term.isascii()]
    return reduce(operator.or_, (SearchQuery(term, config="english", search_type="plain") for term in terms)) if terms else None


def prepared_sections(article, context, section_offset, passage_offset, audit):
    """Search within one authorized, fresh article, including sections after #60."""
    from .passages import Passage

    groups = list(article.sections.filter(retrieval_order__isnull=False).order_by("retrieval_order"))
    blocks = article.paragraphs.filter(retrieval_number__isnull=False)
    query = _query(context)
    if connection.vendor != "postgresql":
        # Development/test backends have no PostgreSQL FTS operators.
        hits = list(blocks.order_by("ordinal").values())
        for block in hits:
            block["rank"] = text_score(block["text"], context) / 10
        hits.sort(key=lambda row: (-row["rank"], row["ordinal"]))
        hits = hits[:MAX_LEXICAL_HITS]
    elif query is not None:
        vector = SearchVector("text", config="english")
        hits = list(blocks.annotate(vector=vector).filter(vector=query)
                    .annotate(rank=SearchRank(vector, query, normalization=32))
                    .order_by("-rank", "ordinal").values("id", "section_id", "retrieval_number", "ordinal",
                                                         "text", "source_anchor", "rank")[:MAX_LEXICAL_HITS])
    else:
        hits = []
    strengths = {}
    for block in hits:
        strengths[block["section_id"]] = max(strengths.get(block["section_id"], 0), min(6, block["rank"] * 60))
    groups.sort(key=lambda group: -(heading_score(group.heading, group.heading_path, context) + strengths.get(group.pk, 0)))
    selected = groups[:MAX_RANKED_SECTIONS]
    selected_ids = {group.pk for group in selected}
    if context.first_line_regimen and connection.vendor == "postgresql":
        # A regimen may name only the drug and numbers, without the disease or
        # "dosing". Bound this supplementary read to sections of this one article.
        details = list(blocks.filter(section_id__in=selected_ids, text__iregex=REGIMEN_NUMBER).order_by("ordinal")
                       .values("id", "section_id", "retrieval_number", "ordinal", "text", "source_anchor")[:MAX_REGIMEN_HITS])
        detail_ids = {row["id"] for row in details}
        hits = [row for row in hits if row["id"] not in detail_ids][:MAX_LEXICAL_HITS - len(details)]
        hits += [{**row, "rank": 0} for row in details]
        audit["regimen_candidate_hits"] = len(details)
    # Preserve opening context/qualifications even when no query word occurs there.
    opening = list(blocks.filter(section_id__in=selected_ids).annotate(
        position=Window(expression=RowNumber(), partition_by=[F("section_id")], order_by=F("ordinal").asc())
    ).filter(position__lte=2).order_by("ordinal").values("id", "section_id", "retrieval_number", "ordinal", "text", "source_anchor"))
    pooled = {row["id"]: {**row, "rank": 0} for row in opening}
    pooled.update({row["id"]: row for row in hits if row["section_id"] in selected_ids})
    grouped = {group.pk: [] for group in selected}
    for row in pooled.values():
        grouped[row["section_id"]].append(row)
    result = []
    for group in selected:
        rows = sorted(grouped[group.pk], key=lambda row: (-(row["rank"] + text_score(row["text"], context) * .02), row["ordinal"]))
        passages = [Passage(id=f"P{passage_offset + row['retrieval_number']}", article_id=article.source_id,
            title=article.title, section=group.heading, text=row["text"], content_hash=article.content_hash,
            target={"screen": "uptodateArticle", "params": {"id": article.source_id, "title": article.title,
                "sectionId": group.source_id, "searchAnchor": row["source_anchor"], "searchContentHash": article.content_hash}})
            for row in rows]
        if passages:
            result.append({"id": f"T{section_offset + group.retrieval_order + 1}", "article_id": article.source_id,
                "title": article.title, "heading": group.heading, "preview": " ".join(p.text for p in passages[:2])[:280],
                "passages": passages})
    audit.update(lexical_engine="postgresql_fts" if connection.vendor == "postgresql" else "memory",
                 lexical_version=LEXICAL_VERSION, lexical_candidate_sections=len(groups), lexical_hits=len(hits))
    if len(groups) > len(selected) or article.eligible_block_count > len(pooled):
        audit["limited"] = True
    return result, article.eligible_block_count


def bounded_passages(sections, selected_ids, audit):
    by_id = {section["id"]: section for section in sections}
    groups = [by_id[identifier]["passages"] for identifier in selected_ids]
    candidates = [group[depth] for depth in range(max(map(len, groups), default=0)) for group in groups if depth < len(group)]
    result, characters = [], 0
    for passage in candidates:
        if len(result) >= MAX_RANKED_PASSAGES:
            break
        if characters + len(passage.text) > MAX_PASSAGE_CHARACTERS:
            continue
        result.append(passage)
        characters += len(passage.text)
    if len(result) < len(candidates):
        audit["limited"] = True
    audit.update(selected_sections=len(groups), selected_passages=len(result), selected_passage_characters=characters)
    return result


# Suffix rules normalize inflections so hypertensive<->hypertension,
# emergencies<->emergency and diseases<->disease share one stem.
_STEM_RULES = (("ations", ""), ("ation", ""), ("ically", "ic"), ("ical", "ic"), ("ics", "ic"),
               ("ic", ""), ("ally", "al"), ("ous", ""), ("ives", ""), ("ive", ""),
               ("ions", ""), ("ion", ""), ("ies", "y"), ("ing", ""), ("ed", ""),
               ("es", ""), ("s", ""), ("e", ""))


@lru_cache(maxsize=65536)
def title_stem(token):
    token = (token or "").lower()
    for suffix, replacement in _STEM_RULES:
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            return token[:-len(suffix)] + replacement
    return token


# Clinical abbreviations and equivalent vocabulary used only for matching
# source labels/blocks to a question; they never become clinical claims.
CLINICAL_EXPANSIONS = {
    "bp": ("blood", "pressure"),
    "htn": ("hypertension",),
    "ich": ("intracerebral", "hemorrhage"),
    "sah": ("subarachnoid", "hemorrhage"),
    "ais": ("acute", "ischemic", "stroke"),
    "tia": ("transient", "ischemic", "attack"),
    "dvt": ("deep", "vein", "thrombosis"),
    "pe": ("pulmonary", "embolism"),
    "uti": ("urinary", "tract", "infection"),
    "ckd": ("chronic", "kidney", "disease"),
    "acs": ("acute", "coronary", "syndrome"),
}
CLINICAL_GROUPS = (
    frozenset({"hypertens", "blood", "pressur"}),
    frozenset({"renal", "kidney"}),
    frozenset({"hepatic", "liver"}),
    frozenset({"pediatric", "children", "child"}),
)


def clinical_terms(text, words=None):
    """Stemmed comparison terms with common clinical synonyms/abbreviations."""
    words = tokens(text or "") if words is None else list(words)
    unique_words = set(words)
    result = set()
    for word in unique_words:
        if word in STOP_WORDS:
            continue
        stem = title_stem(word)
        result.add(stem)
        for extra in CLINICAL_EXPANSIONS.get(word, ()):
            result.add(title_stem(extra))
    # hypertension <-> high blood pressure and other equivalence groups
    stems = set(result)
    for group in CLINICAL_GROUPS:
        if stems & group:
            result.update(group)
    if "blood" in unique_words and "pressure" in unique_words:
        result.update({"hypertens", "blood", "pressur"})
    return result
