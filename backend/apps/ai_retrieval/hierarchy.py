"""Hierarchical article -> section subtree -> full paragraph retrieval.

The selection order is strictly top-down and never starts from chunks:

1. Rank articles by title relevance (without raw title length beating a
   primary management chapter).
2. Inside each article, score every real section node (article title ->
   section -> subsection -> sub-subsection -> deeper levels) by its own
   heading/path relevance. Chunk scores are only a tiny tiebreak, never an
   early gate or a dominant term.
3. Select every matching heading at every level (no ancestor flattening and no
   per-article/total subtree cap) and expand each selected node to its full
   subtree.
4. Load ALL paragraphs of the selected sections (all exclusion reasons except
   navigation rows) without ordinal caps or chunk pre-selection.
"""
from collections import defaultdict
from functools import lru_cache
import re

from django.conf import settings
from django.db.models import Q

from apps.ai_lab import lexical
from apps.ai_lab.models import ReferenceParagraph, ReferenceSection
from . import regimens


def _active_conditions(profile):
    """Tuple of active condition names in profile order (hashable for caching)."""
    active = []
    for row in (profile or {}).get("conditions", ()) or ():
        if isinstance(row, dict):
            if row.get("status") == "excluded" or not row.get("name"):
                continue
            active.append(str(row["name"]))
        elif isinstance(row, str) and row.strip():
            active.append(row.strip())
    return tuple(active)


@lru_cache(maxsize=64)
def _split_conditions(active):
    if not active:
        return (), ()
    return active[:1], active[1:]


def _weighted_conditions(profile):
    """Active conditions split into (primary, modifiers) preserving order.

    The first named condition is the question's primary disease; additional
    comorbid conditions are modifiers and must not outweigh it in title or
    section ranking. String rows are tolerated for legacy/unvalidated profiles.
    """
    return _split_conditions(_active_conditions(profile))


@lru_cache(maxsize=64)
def _prepared_conditions_for(active):
    primary, modifiers = _split_conditions(active)
    return (
        tuple(regimens.prepare_condition(cond) for cond in primary),
        tuple(regimens.prepare_condition(cond) for cond in modifiers),
    )


def _prepared_conditions(profile):
    """Normalized primary/modifier conditions prepared once per profile."""
    return _prepared_conditions_for(_active_conditions(profile))


@lru_cache(maxsize=128)
def _condition_stem_groups(names, *, exclude_digits=False):
    groups = []
    for cond in names:
        stems = frozenset(
            lexical.title_stem(word) for word in lexical.tokens(cond)
            if word not in lexical.STOP_WORDS and not (exclude_digits and word.isdigit())
        )
        if stems:
            groups.append(stems)
    return tuple(groups)


# Structural disease-qualifier detection replaces the old diabetes-centric
# syndrome list. A title/section that adds an unrequested disease qualifier
# ("Treatment of seizures in patients with brain tumors", "Diabetic
# ketoacidosis in pregnancy" for a diabetes question) ranks below the article
# that matches the requested condition and therapy.
DISEASE_TERM = re.compile(
    r"\b(?:[a-z]+(?:osis|oses|itis|itides|oma|omas|opathy|opathies|emia|emias)|"
    r"tumors?|tumours?|cancers?|carcinoma\w*|lymphomas?|sarcomas?|leukemias?|"
    r"syndromes?|diseases?|disorders?|failure|infarction|hemorrhage|haemorrhage|"
    r"seizures?|epilepsy|depressions?|anxiety|asthma|copd|stroke|infections?|"
    r"abscess\w*|anemias?|anaemias?|thrombosis|embolism|ulcers?|fractures?|"
    r"dementia|sclerosis|hypertension|diabetes|hypothyroidism|hyperthyroidism|"
    r"hyperlipidemia|preeclampsia|eclampsia)\b", re.I)
PATIENT_QUALIFIER = re.compile(
    r"\b(?:in|among|for)\s+(?:[a-z-]+\s+){0,2}?"
    r"(?:patients|people|persons|individuals|women|men|children|adults|adolescents|elderly)\s+"
    r"(?:with|who\s+have)\s+(?P<qualifier>[^:;,(.]+)", re.I)
WITH_QUALIFIER = re.compile(r"\bwith\s+(?P<qualifier>[^:;,(.]+)", re.I)
NON_CLINICAL_TITLE = re.compile(
    r"\b(?:patient education|information for patients|beyond the basics|"
    r"society guideline|practice guideline|editorial|erratum|correction)\b", re.I)
PRIMARY_THERAPY_TITLE = re.compile(
    r"\b(?:management|treatment|pharmacotherap\w*|pharmacologic\w*|drug therapy|"
    r"medications?|glycemic|glucose|insulin|dosing|dosage|regimens?|therap\w*|"
    r"pregnancy management|obstetric issues|first[-\s]line|initial therapy|"
    r"choosing initial|initial treatment|selection)\b", re.I)
BACKGROUND_SECTION = re.compile(
    r"\b(?:introduction|epidemiology|pathogenesis|pathophysiology|etiology|"
    r"aetiology|definition|society guideline links?|references?|"
    r"acknowledg\w*|prognosis|brand names?|information for patients|"
    r"patient education)\b", re.I)
DOSING_SECTION = re.compile(
    r"\b(?:insulin|pharmacotherap\w*|pharmacologic\w*|drug therapy|medication|"
    r"dosing|dosage|administration|regimens?|treatment|management|therapy|"
    r"glycemic|glucose|oral (?:agents?|hypoglycemic|antihyperglycemic)|"
    r"noninsulin|summary(?: and recommendations)?|recommendations?|"
    r"initial|first[-\s]line|choosing|selection|monotherapy|"
    r"antiseizure|antiepileptic|antidepressants?|ssris?|snris?)\b", re.I)
DOSING_HIGH_PRIORITY = re.compile(
    r"\b(?:insulin|pharmacotherap\w*|drug therapy|dosing|dosage|"
    r"administration|regimens?|noninsulin|oral (?:agents?|hypoglycemic|antihyperglycemic)|"
    r"initial|first[-\s]line|choosing|selection|monotherapy|"
    r"antiseizure|antiepileptic|antidepressants?|ssris?|snris?)\b", re.I)
SUBTREE_DOSING_PATH = re.compile(r"\bdos(?:e|es|ing|age)\b(?!\s+forms?)", re.I)
# Section selection is heading-first. Article title relevance orders the
# articles themselves (``rank_articles``) and is never added as an
# article-wide constant to every section: that constant used to hide missing
# sub-heading matches and let an unrelated article's generic section score
# like a specific one. A chunk score is only a bounded tiebreak.
CHUNK_TIEBREAK_WEIGHT = 0.25
SECTION_DIRECT_MIN = 4.0
# Paragraphs carry their own relevance (lexical text score + the chunk's real
# cosine similarity when the paragraph belongs to one). A heading is ranked by
# its most relevant paragraphs so a sub-heading without the question's literal
# words can still outrank a generic parent heading.
PARAGRAPH_VECTOR_WEIGHT = 20.0
SECTION_HEADING_WEIGHT = 1.0
SECTION_PARAGRAPH_SECOND_WEIGHT = 0.25
LEVEL_SELECT_RATIO = 0.4
# Deprecated compatibility names (no longer used to flatten or prune sections).
ARTICLE_SCORE_WEIGHT = 0.0
SUBTREE_FLOOR_RATIO = 0.0
SUBTREE_FLOOR_MIN = 0.0
# Words that may follow a qualifier without naming another disease.
QUALIFIER_FILLER = frozenset({
    "mild", "moderate", "severe", "chronic", "acute", "adult", "adults",
    "pediatric", "children", "older", "elderly", "pregnant", "women", "men",
    "renal", "hepatic", "kidney", "liver",
    "impairment", "dysfunction", "patients", "people",
    "specific", "known", "underlying", "certain", "other", "medical",
})
QUALIFIER_FILLER_STEMS = frozenset(lexical.title_stem(word) for word in QUALIFIER_FILLER)


def _profile_terms(profile):
    if not isinstance(profile, dict):
        return ()
    parts = [str(profile.get("focus") or "")]
    for row in profile.get("conditions", ()) or ():
        parts.append(row.get("name", "") if isinstance(row, dict) else str(row))
    for item in profile.get("medications", ()) or ():
        parts.append(str(item))
    for item in profile.get("constraints", ()) or ():
        parts.append(str(item))
    return tuple(parts)


@lru_cache(maxsize=128)
def _requested_terms_cached(query, parts):
    return frozenset(lexical.tokens(" ".join((query or "", *parts))))


def _requested_terms(query, profile=None):
    return _requested_terms_cached(query or "", _profile_terms(profile))


@lru_cache(maxsize=128)
def _requested_stems_cached(query, parts):
    return frozenset(
        lexical.title_stem(token)
        for token in _requested_terms_cached(query, parts)
        if token not in lexical.STOP_WORDS
    )


def _requested_stems(query, profile=None):
    return _requested_stems_cached(query or "", _profile_terms(profile))


def _unrequested_disease_stems(text, asked_stems):
    """Disease terms in ``text`` whose stems were not asked about."""
    stems = set()
    for token in lexical.tokens(text or ""):
        if token.isdigit() or token in lexical.STOP_WORDS or token in QUALIFIER_FILLER:
            continue
        if not DISEASE_TERM.search(token):
            continue
        stem = lexical.title_stem(token)
        if stem not in asked_stems and stem not in QUALIFIER_FILLER_STEMS:
            stems.add(stem)
    return stems


def unrequested_qualifier_penalty(text, query="", profile=None, *, intent="general",
                                  allow_unrequested_disease=False):
    """Penalty for an article/section title that adds an unrequested disease.

    Structural, not diabetes-specific: explicit patient-qualifier phrases
    ("in patients with ..."), "with <disease>" clauses, and disease terms in a
    title whose stems are absent from the question/profile all count.

    ``allow_unrequested_disease`` waives only the plain missing-stem disease
    penalty (e.g. an article in the curated topic catalog for the condition
    using the umbrella name "epilepsy" for "focal seizures"); explicit
    patient-qualifier phrases still count.
    """
    lowered = (text or "").lower()
    asked_stems = _requested_stems(query, profile)
    penalty = 0

    def phrase_has_unrequested(phrase):
        return bool(_unrequested_disease_stems(phrase, asked_stems))

    for match in PATIENT_QUALIFIER.finditer(lowered):
        if phrase_has_unrequested(match.group("qualifier")):
            penalty = max(penalty, 12)
    for match in WITH_QUALIFIER.finditer(lowered):
        phrase = match.group("qualifier")
        if DISEASE_TERM.search(phrase) and phrase_has_unrequested(phrase):
            penalty = max(penalty, 10)
    if not allow_unrequested_disease:
        title_unrequested = _unrequested_disease_stems(lowered, asked_stems)
        if title_unrequested:
            penalty = max(penalty, min(16, 8 * len(title_unrequested)))
    return penalty


def unwanted_title_penalty(title, query="", profile=None, *, intent="general",
                           allow_unrequested_disease=False):
    """Penalty for complication/handout/qualifier titles the user did not ask about.

    Returns 0 when the title matches the requested scope cleanly, and a
    positive integer when it focuses on an unrequested disease qualifier or is
    a patient handout.
    """
    lowered = (title or "").lower()
    asked_words = _requested_terms(query, profile)
    penalty = 0
    if NON_CLINICAL_TITLE.search(lowered) and "patient" not in asked_words:
        penalty += 12
    penalty += unrequested_qualifier_penalty(
        lowered, query, profile, intent=intent,
        allow_unrequested_disease=allow_unrequested_disease,
    )
    therapy_intent = intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
    if therapy_intent and re.search(r"\b(?:diagnosis|diagnostic|epidemiology|pathogenesis)\b", lowered):
        if not PRIMARY_THERAPY_TITLE.search(lowered):
            penalty += 4
    return penalty


def article_title_score(title, query, *, context=None, profile=None, audience="general",
                        lookup_kind="topic", intent="general", concepts=(),
                        condition_catalog_hit=False):
    """Numeric relevance score for an article title (higher is better).

    Raw title length is deliberately NOT a primary factor so a descriptive
    management article beats a short complication title.

    ``condition_catalog_hit`` is true when the article belongs to the curator
    alias/topic list of the asked condition (e.g. *focal seizures* -> the
    epilepsy chapter titled "Initial treatment of epilepsy in adults"). It
    counts as a condition match and adds a small curated bonus; the generic
    unrequested-disease penalty is waived for it while explicit patient
    qualifiers ("... in patients with brain tumors") still subtract.
    """
    lowered = (title or "").lower()
    title_words = set(lexical.tokens(lowered))
    title_stems = {lexical.title_stem(word) for word in title_words}
    score = 0.0
    catalog_hit = bool(condition_catalog_hit)

    # Flexible condition matching (token-order-independent + plural/singular).
    # The primary condition outweighs comorbid modifiers so an article titled
    # after a secondary condition cannot displace the main disease chapter.
    primary_conditions, modifier_conditions = _weighted_conditions(profile)
    primary_hit = modifier_hit = False
    if primary_conditions or modifier_conditions:
        scope = regimens.prepare_scope(lowered)
        primary_prepared, modifier_prepared = _prepared_conditions(profile)
        primary_hit = any(
            regimens.condition_matches_prepared(prepared, scope)
            for prepared in primary_prepared
        )
        modifier_hit = any(
            regimens.condition_matches_prepared(prepared, scope)
            for prepared in modifier_prepared
        )
        if catalog_hit and primary_conditions:
            primary_hit = True
        if primary_hit:
            score += 24.0
        else:
            for group in _condition_stem_groups(primary_conditions):
                score += 10.0 * len(group & title_stems) / len(group)
        if modifier_hit:
            score += 14.0
        else:
            for group in _condition_stem_groups(modifier_conditions):
                score += 6.0 * len(group & title_stems) / len(group)
    if catalog_hit:
        score += 12.0

    # Context/population alignment using context_words (pregestational/antenatal/
    # obstetric/maternal <-> pregnancy).
    if context is not None:
        matched_constraints = lexical.matching_constraints(lowered, context)
        score += 18.0 * len(matched_constraints)
        score += lexical.heading_score(title, [title], context)
        score += 12.0 * lexical.therapy_title_fit(title, context)
        if (context.constraints and (primary_conditions or modifier_conditions)
                and matched_constraints and (primary_hit or modifier_hit)):
            score += 16.0

    concept_set = set(concepts) or _requested_stems(query, profile)
    if concept_set:
        concept_stems = {lexical.title_stem(word) for word in concept_set}
        score += 8.0 * len(title_stems & concept_stems) / max(1, min(len(concept_stems), 6))

    # Therapy / management affinity when asking about treatment or dosing.
    if intent in {"treatment", "drug_therapy", "dose", "renal_dose"}:
        if PRIMARY_THERAPY_TITLE.search(lowered):
            score += 14.0
        if re.search(r"\b(?:glycemic|insulin|pharmacotherap\w*|drug therapy|dosing|dosage)\b", lowered):
            score += 10.0
        if "pregnancy management" in lowered or "obstetric issues" in lowered:
            score += 10.0

    # Drug monograph edition match.
    is_drug = "drug information" in lowered
    if lookup_kind == "drug" and is_drug:
        score += 25.0
    if audience == "pediatric":
        score += 10.0 if title_words & {"pediatric", "paediatric", "children", "infant", "neonate"} else -10.0
    elif audience == "adult" and (title_words & {"pediatric", "paediatric", "children", "infant", "neonate"}):
        score -= 15.0

    score -= unwanted_title_penalty(
        title, query, profile, intent=intent,
        allow_unrequested_disease=catalog_hit,
    )
    return score


def _ranked_articles_with_scores(articles, query, *, context=None, profile=None,
                                 audience="general", lookup_kind="topic", intent="general",
                                 preferred=(), limit=16, condition_catalog_ids=()):
    preferred = set(preferred)
    catalog_ids = set(condition_catalog_ids or ())
    concepts = _requested_stems(query, profile)
    scored = []
    for article in articles:
        score = article_title_score(
            article.title, query, context=context, profile=profile,
            audience=audience, lookup_kind=lookup_kind, intent=intent, concepts=concepts,
            condition_catalog_hit=article.source_id in catalog_ids,
        )
        scored.append((article, score))
    scored.sort(key=lambda item: (
        -round(item[1], 4),
        # The planner's preferred list breaks ties between comparable
        # titles; it must not lift a weakly matching article above one
        # whose title actually matches the question's condition/context.
        item[0].source_id not in preferred,
        len(item[0].title),
        item[0].source_id,
    ))
    if limit:
        scored = scored[:max(1, limit)]
    return scored


def rank_articles(articles, query, *, context=None, profile=None, audience="general",
                  lookup_kind="topic", intent="general", preferred=(), limit=16,
                  condition_catalog_ids=()):
    """Rank article objects by clinical title relevance and return up to ``limit``."""
    return [
        article for article, _score in _ranked_articles_with_scores(
            articles, query, context=context, profile=profile, audience=audience,
            lookup_kind=lookup_kind, intent=intent, preferred=preferred, limit=limit,
            condition_catalog_ids=condition_catalog_ids,
        )
    ]


def build_section_tree(sections):
    """Return (by_id, children_by_parent, roots) for an article's sections.

    Uses stored ``parent_id`` when ``hierarchy_known`` is True, and falls back
    to ``heading_path`` prefix nesting for legacy/incomplete snapshots so the
    real hierarchy (article -> section -> subsection -> sub-subsection -> ...)
    is always preserved.
    """
    ordered = sorted(sections, key=lambda s: s.ordinal)
    by_id = {section.pk: section for section in ordered}
    children = defaultdict(list)
    roots = []
    path_owner = {}
    for section in ordered:
        parent_id = section.parent_id if (section.hierarchy_known and section.parent_id in by_id) else None
        if parent_id is None:
            path = tuple(section.heading_path or ([section.heading] if section.heading else []))
            for depth in range(len(path) - 1, 0, -1):
                prefix = path[:depth]
                if prefix in path_owner and path_owner[prefix] != section.pk:
                    parent_id = path_owner[prefix]
                    break
            if path:
                path_owner[path] = section.pk
        if parent_id is not None:
            children[parent_id].append(section.pk)
        else:
            roots.append(section.pk)
    return by_id, children, roots


def _descendant_ids(root_id, children):
    result, pending, seen = [], [root_id], {root_id}
    while pending:
        current = pending.pop()
        result.append(current)
        for child_id in children.get(current, ()):
            if child_id not in seen:
                seen.add(child_id)
                pending.append(child_id)
    return result


def _section_path_text(section):
    path = section.heading_path or ([section.heading] if section.heading else [])
    return " > ".join(str(part) for part in path if part)


def _prune_covered_roots(scored_roots, children):
    """Keep the highest-scoring non-overlapping roots (ancestor covers descendant)."""
    kept = []
    covered = set()
    for score, section_id in scored_roots:
        if section_id in covered:
            continue
        kept.append((score, section_id))
        covered.update(_descendant_ids(section_id, children))
    return kept


def _chunk_scores_by_section(sections, paragraphs_to_section, chunks, chunk_scores):
    """Map section_id -> list of chunk relevance scores inside that section."""
    per_section = defaultdict(list)
    if not chunks:
        return per_section
    path_to_ids = defaultdict(list)
    for section in sections:
        path = tuple(section.heading_path or ([section.heading] if section.heading else []))
        path_to_ids[path].append(section.pk)
    for chunk in chunks:
        score = float((chunk_scores or {}).get(chunk.pk, 0.0))
        if score <= 0:
            continue
        matched = set()
        for block_id in (getattr(chunk, "block_ids", None) or ()):
            sid = paragraphs_to_section.get(block_id)
            if sid is not None:
                matched.add(sid)
        if not matched:
            path = tuple(getattr(chunk, "heading_path", None) or ([getattr(chunk, "heading", "")] if getattr(chunk, "heading", "") else []))
            matched.update(path_to_ids.get(path, ()))
        for sid in matched:
            per_section[sid].append(score)
    return per_section


def paragraph_score(text, query, *, context, profile=None, intent="general", vector_score=0.0,
                    prepared_conditions=None):
    """Independent relevance score for one original paragraph.

    The paragraph is scored on its own text (question terms, requested aspects,
    first-line preference and dose hints through ``lexical.text_score``) plus
    the real cosine similarity of its chunk when available. It never inherits
    a section-wide score, so two paragraphs in the same section can rank
    differently and the most relevant paragraphs can be guaranteed for the
    writer without any fixed count.
    """
    text = text or ""
    initial = None
    if context.first_line_regimen or context.first_line_preference:
        initial = lexical.initial_match((), text)
    score = float(lexical.text_score(text, context, initial=initial))
    if prepared_conditions is None:
        prepared_conditions = _prepared_conditions(profile)
    primary, modifiers = prepared_conditions
    if primary or modifiers:
        scope = regimens.prepare_scope(text)
        for condition in primary:
            if regimens.condition_matches_prepared(condition, scope):
                score += 4.0
        for condition in modifiers:
            if regimens.condition_matches_prepared(condition, scope):
                score += 2.0
    if context.first_line_preference:
        # First-line content is a soft positive signal, never a filter on
        # later-line or maintenance paragraphs.
        if initial is None:
            initial = lexical.initial_match((), text)
        score += 6.0 * initial
    score += PARAGRAPH_VECTOR_WEIGHT * max(0.0, min(1.0, float(vector_score or 0.0)))
    return score


def score_paragraph_rows(rows, query, *, context, profile=None, intent="general", block_scores=None):
    """Score each paragraph independently on its own text plus its chunk cosine."""
    block_scores = block_scores or {}
    prepared = _prepared_conditions(profile)
    return {
        row.pk: paragraph_score(
            row.text, query, context=context, profile=profile,
            intent=intent, vector_score=block_scores.get(row.pk, 0.0),
            prepared_conditions=prepared,
        )
        for row in rows
    }


def combine_section_score(heading_score, paragraph_scores=()):
    """Heading relevance plus its most relevant paragraphs.

    The best paragraph dominates (plus a smaller contribution from the second
    best), so a sub-section whose paragraphs are more relevant ranks above a
    generic parent even when the parent's heading repeats the question words.
    """
    values = sorted((float(value) for value in (paragraph_scores or ())), reverse=True)
    best = values[0] if values else 0.0
    second = values[1] if len(values) > 1 else 0.0
    paragraph_signal = best + SECTION_PARAGRAPH_SECOND_WEIGHT * second
    return SECTION_HEADING_WEIGHT * float(heading_score or 0.0) + paragraph_signal


def score_article_sections(article, sections, query, *, context, chunks=(),
                           chunk_scores=None, paragraphs_to_section=None,
                           profile=None, audience="general", lookup_kind="topic",
                           intent="general", paragraph_scores=None):
    """Score every section node of an article from its own heading and path.

    Returns ``(scored, by_id, children)`` where ``scored`` contains every
    section sorted by relevance. Without ``paragraph_scores`` the score is the
    direct heading/path relevance (kept for title-only callers/tests). When
    ``paragraph_scores`` ({section_id: [paragraph score, ...]}) is supplied,
    each heading is ranked by heading relevance plus its most relevant
    paragraphs. Chunk scores contribute only a bounded tiebreak
    (``CHUNK_TIEBREAK_WEIGHT``); ancestors are not boosted by their children,
    so a specific sub-heading is never masked by a generic parent.
    """
    if not sections:
        return [], {}, {}
    by_id, children, _roots = build_section_tree(sections)
    therapy_intent = (intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
                      or lexical.regimen_evidence(profile))
    primary_conditions, modifier_conditions = _weighted_conditions(profile)
    primary_condition_stems = _condition_stem_groups(primary_conditions, exclude_digits=True)
    modifier_condition_stems = _condition_stem_groups(modifier_conditions, exclude_digits=True)
    condition_stems = [*primary_condition_stems, *modifier_condition_stems]
    conditions = [*primary_conditions, *modifier_conditions]
    primary_prepared, modifier_prepared = _prepared_conditions(profile)
    direct_scores = {}
    section_chunk_map = _chunk_scores_by_section(
        sections, paragraphs_to_section or {}, chunks, chunk_scores,
    )
    for section in sections:
        path_text = _section_path_text(section)
        heading = section.heading or ""
        path_tuple = tuple(section.heading_path or ([heading] if heading else []))
        if therapy_intent and BACKGROUND_SECTION.search(path_text) and not DOSING_HIGH_PRIORITY.search(heading):
            direct_scores[section.pk] = -100.0
            continue
        score = lexical.heading_score(heading, path_tuple, context)
        score += 12.0 * len(lexical.matching_constraints(path_text, context))
        # Condition match on this section path: explicit regimen match gives the
        # full bonus; token/stem overlap gives a proportional bonus. An
        # unrequested disease qualifier ("... in patients with brain tumors")
        # subtracts instead of pulling that subtree into the answer.
        if conditions:
            path_scope = regimens.prepare_scope(path_text)
            primary_hit = any(regimens.condition_matches_prepared(prepared, path_scope)
                              for prepared in primary_prepared)
            modifier_hit = any(regimens.condition_matches_prepared(prepared, path_scope)
                               for prepared in modifier_prepared)
            if primary_hit:
                score += 16.0
            if modifier_hit:
                score += 8.0
            if not (primary_hit or modifier_hit) and condition_stems:
                path_stems = {lexical.title_stem(word) for word in lexical.tokens(path_text)
                              if word not in lexical.STOP_WORDS}
                primary_overlap = max((len(group & path_stems) / len(group)
                                       for group in primary_condition_stems), default=0.0)
                modifier_overlap = max((len(group & path_stems) / len(group)
                                        for group in modifier_condition_stems), default=0.0)
                # Partial primary overlap still outweighs a partial modifier hit.
                score += max(12.0 * primary_overlap, 6.0 * modifier_overlap)
        score -= unrequested_qualifier_penalty(path_text, query, profile, intent=intent)
        if therapy_intent:
            if DOSING_HIGH_PRIORITY.search(heading):
                score += 18.0
            elif DOSING_HIGH_PRIORITY.search(path_text):
                score += 10.0
            elif DOSING_SECTION.search(path_text):
                score += 6.0
        # Chunk evidence is a tiebreak only: it must never dominate a heading
        # match or lift an unrelated section above a matching sub-heading.
        c_scores = section_chunk_map.get(section.pk)
        if c_scores:
            score += CHUNK_TIEBREAK_WEIGHT * min(1.0, max(c_scores))
        direct_scores[section.pk] = score

    # No subtree bubbling and no article-wide constant: every section keeps
    # exactly the relevance of its own heading/path, optionally combined with
    # the independently scored paragraphs that belong to it.
    final_scores = direct_scores
    if paragraph_scores is not None:
        final_scores = {
            section.pk: combine_section_score(
                direct_scores[section.pk], paragraph_scores.get(section.pk, ()),
            )
            for section in sections
        }
    ranked = sorted(
        ((final_scores[s.pk], s.ordinal, s.pk) for s in sections),
        key=lambda item: (-item[0], item[1]),
    )
    return [(score, sid) for score, _ord, sid in ranked], by_id, children


PEDIATRIC_TITLE = re.compile(
    r"\b(?:pediatric|paediatric|children|child|childhood|infants?|neonat\w*)\b", re.I)


def is_excluded_article_title(title, query="", profile=None, *, audience="general", has_non_pediatric=True):
    """True when an article should be excluded from clinical subtree selection.

    - Patient education / non-clinical handouts are always excluded unless the
      user explicitly asked for patient education / guidelines (audience=patient
      or "patient" in requested terms).
    - Pediatric-titled articles are excluded for adult audience, and for general
      audience when the question did not ask about children and at least one
      non-pediatric clinical article exists.
    """
    lowered = (title or "").lower()
    asked = _requested_terms(query, profile)
    if NON_CLINICAL_TITLE.search(lowered):
        if audience != "patient" and "patient" not in asked and "guideline" not in asked and "guidelines" not in asked:
            return True
    if PEDIATRIC_TITLE.search(lowered):
        ped_asked = audience == "pediatric" or bool(asked & {"pediatric", "paediatric", "children", "child", "infant", "infants", "neonate", "neonates", "neonatal", "adolescent", "adolescents"})
        if not ped_asked and (audience == "adult" or has_non_pediatric):
            return True
    return False


def select_section_subtrees(generation_id, articles, query, *, context,
                            chunks=(), chunk_scores=None, profile=None,
                            audience="general", lookup_kind="topic", intent="general",
                            max_subtrees_per_article=None, max_total_subtrees=None,
                            max_articles=None, min_title_score=None,
                            condition_catalog_ids=(), semantic_score_fn=None,
                            exclude_paragraph_ids=()):
    """Select the most relevant heading subtrees across the top-gated articles.

    Selection is title -> section -> subsection -> ...: articles are gated by
    the asked condition (title match or the condition's curated alias/topic
    catalog) and by title score, then capped at ``max_articles``. Each article
    keeps at most ``max_subtrees_per_article`` headings (the highest combined
    heading + paragraph scores) and the total is capped at
    ``max_total_subtrees``. Defaults come from the Phase A settings
    (``AI_LAB_HIERARCHY_*``); explicit ``0`` keeps the legacy unlimited behaviour
    for callers/tests that ask for it. Returns ``(rows, audit)`` where ``rows``
    are ``ReferenceParagraph`` instances ordered by article priority and
    paragraph relevance. Every paragraph of a selected section enters scope
    (all exclusion reasons except ``navigation``).
    """
    if not articles:
        return [], {"enabled": True, "articles": 0, "subtrees": 0, "paragraphs": 0, "selected": []}

    if max_subtrees_per_article is None:
        max_subtrees_per_article = int(getattr(
            settings, "AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE", 0) or 0)
    if max_total_subtrees is None:
        max_total_subtrees = int(getattr(
            settings, "AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES", 0) or 0)
    if max_articles is None:
        max_articles = int(getattr(settings, "AI_LAB_HIERARCHY_ARTICLES", 0) or 0)
    if min_title_score is None:
        min_title_score = float(getattr(
            settings, "AI_LAB_HIERARCHY_MIN_TITLE_SCORE", 0.0) or 0.0)
    catalog_ids = set(condition_catalog_ids or ())

    # Exclude non-clinical handouts (patient education, etc.) and irrelevant
    # pediatric-titled articles before scoring subtrees (Phase 5 item و-۴).
    clinical_articles = [
        article for article in articles
        if not is_excluded_article_title(
            article.title, query, profile, audience=audience, has_non_pediatric=False
        )
    ]
    has_non_pediatric = any(not PEDIATRIC_TITLE.search(article.title or "") for article in clinical_articles)
    filtered_articles = [
        article for article in clinical_articles
        if not is_excluded_article_title(
            article.title, query, profile, audience=audience, has_non_pediatric=has_non_pediatric
        )
    ]
    if not filtered_articles:
        return [], {"enabled": True, "articles": 0, "subtrees": 0, "paragraphs": 0, "selected": []}

    ranked_scored = _ranked_articles_with_scores(
        filtered_articles, query, context=context, profile=profile,
        audience=audience, lookup_kind=lookup_kind, intent=intent,
        limit=len(filtered_articles), condition_catalog_ids=catalog_ids,
    )
    # Phase A article gate: the article must be anchored to an asked condition
    # (title match or the condition's curated alias/topic catalog), so generic
    # "Treatment/Management/Pharmacotherapy" chapters of unrelated diseases do
    # not enter just because they repeat a therapy keyword. Questions with no
    # named condition keep the title-score path.
    primary_conditions, modifier_conditions = _weighted_conditions(profile)
    active_conditions = [*primary_conditions, *modifier_conditions]
    if active_conditions:
        anchored = [
            (article, score) for article, score in ranked_scored
            if article.source_id in catalog_ids
            or any(regimens.condition_matches(condition, article.title or "")
                   for condition in active_conditions)
        ]
        ranked_scored = anchored or ranked_scored[:1]
    # Calibrated title-score floor (default 50): only strongly matching articles
    # enter. When nothing reaches it, keep the single best title-ranked article
    # as the starting chapter instead of the long tail of weak titles.
    if float(min_title_score or 0.0) > 0:
        above = [
            (article, score) for article, score in ranked_scored
            if score >= float(min_title_score)
        ]
        ranked_scored = above or ranked_scored[:1]
    # Semantic condition gate: embeddings compare each candidate's head title
    # (the part before the colon: "Major depressive disorder in adults") with
    # both the asked condition and the full query. This rejects stem/alias
    # false positives (e.g. "Geriatric bipolar disorder: Treatment of mania
    # and major depression" for major depressive disorder) while still
    # accepting umbrella titles ("Initial treatment of epilepsy in adults" for
    # focal seizures). A retrieval-supplied callback keeps this layer pure and
    # falls back silently when embeddings are unavailable.
    if (active_conditions and semantic_score_fn is not None and ranked_scored
            and bool(getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_GATE", True))):
        semantic_limit = int(getattr(
            settings, "AI_LAB_HIERARCHY_SEMANTIC_CANDIDATES", 64) or 64)
        candidates = ranked_scored[:max(1, semantic_limit)]
        try:
            semantic_scores = semantic_score_fn(
                {article.source_id: article.title for article, _score in candidates},
                active_conditions, query,
            ) or {}
        except Exception:
            semantic_scores = {}
        if semantic_scores:
            best = max(semantic_scores.values())
            floor = max(
                float(getattr(settings, "AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE", 0.20) or 0.0),
                best * float(getattr(settings, "AI_LAB_HIERARCHY_SEMANTIC_RATIO", 0.70) or 0.70),
            )
            kept = [
                (article, score) for article, score in ranked_scored
                if semantic_scores.get(article.source_id, 0.0) >= floor
            ]
            if kept:
                ranked_scored = kept
            else:
                ranked_scored = sorted(
                    ranked_scored,
                    key=lambda item: -semantic_scores.get(item[0].source_id, 0.0),
                )[:1]
    ranked_articles = [article for article, _score in ranked_scored]
    article_cap = int(max_articles or 0)
    if article_cap > 0:
        # Only the top title-ranked, condition-anchored articles are scored:
        # every additional article multiplies section/paragraph scoring work.
        ranked_articles = ranked_articles[:article_cap]
    # Index chunks per article once so we never re-scan unrelated articles.
    chunks_by_article = defaultdict(list)
    chunk_block_ids = set()
    for chunk in chunks:
        chunks_by_article[chunk.source_id].append(chunk)
        for bid in (getattr(chunk, "block_ids", None) or ()):
            chunk_block_ids.add(bid)

    paragraphs_to_section = {}
    if chunk_block_ids:
        for pk, sid in ReferenceParagraph.objects.filter(pk__in=list(chunk_block_ids)).values_list("pk", "section_id"):
            paragraphs_to_section[pk] = sid

    all_sections = defaultdict(list)
    article_pks = [article.pk for article in ranked_articles]
    for section in ReferenceSection.objects.filter(article_id__in=article_pks).order_by("article_id", "ordinal"):
        all_sections[section.article_id].append(section)

    chosen_entries = []
    article_choices = []
    article_trees = {}
    article_block_scores = {}
    paragraph_row_scores = {}
    for article_index, article in enumerate(ranked_articles):
        sections = all_sections.get(article.pk, [])
        if not sections:
            continue
        scored, by_id, children = score_article_sections(
            article, sections, query, context=context,
            chunks=chunks_by_article.get(article.source_id, ()),
            chunk_scores=chunk_scores,
            paragraphs_to_section=paragraphs_to_section,
            profile=profile, audience=audience,
            lookup_kind=lookup_kind, intent=intent,
        )
        heading_scores = {sid: value for value, sid in scored}
        child_ids = {child for kids in children.values() for child in kids}
        roots = [section.pk for section in sorted(sections, key=lambda item: item.ordinal)
                 if section.pk not in child_ids]
        block_scores = {}
        for chunk in chunks_by_article.get(article.source_id, ()):
            sim = float((chunk_scores or {}).get(chunk.pk, 0.0) or 0.0)
            if sim <= 0:
                continue
            for block_id in (getattr(chunk, "block_ids", None) or ()):
                if sim > block_scores.get(block_id, 0.0):
                    block_scores[block_id] = sim
        article_block_scores[article.pk] = block_scores
        paragraph_scores_by_section = {}
        # Load every eligible paragraph of this article's sections in ONE query
        # and score them together. The level loop below visits every node of
        # the tree anyway, so loading per level multiplied the query count by
        # the tree depth without ever skipping work.
        section_ids = [section.pk for section in sections]
        rows_by_section = defaultdict(list)
        for row in ReferenceParagraph.objects.filter(
                section_id__in=section_ids,
        ).exclude(exclusion_reason="navigation").exclude(text__isnull=True).exclude(
                text="").only("pk", "section_id", "text"):
            rows_by_section[row.section_id].append(row)
        article_rows = [row for rows_for_section in rows_by_section.values()
                        for row in rows_for_section]
        if article_rows:
            scored_rows = score_paragraph_rows(
                article_rows, query, context=context, profile=profile,
                intent=intent, block_scores=block_scores,
            )
            paragraph_row_scores.update(scored_rows)
            for sid, rows_for_section in rows_by_section.items():
                paragraph_scores_by_section[sid] = [scored_rows[row.pk] for row in rows_for_section]

        # Strictly top-down level selection: article title selects root
        # sections, then each selected parent selects its children with the
        # child's own heading relevance plus the independently scored
        # paragraphs inside that child. A deeper sub-heading whose paragraphs
        # are more relevant therefore rises above a generic parent.
        selected_ids = []
        combined_scores = {}
        frontier = list(roots)
        levels = 0
        while frontier and levels < 128:
            levels += 1
            evaluated = {
                sid: combine_section_score(
                    heading_scores.get(sid, 0.0), paragraph_scores_by_section.get(sid, ()),
                )
                for sid in frontier
            }
            best = max(evaluated.values()) if evaluated else 0.0
            # Adaptive floor: when a level has a clearly relevant heading, a
            # child/peer must reach the same real relevance floor; when the
            # whole level is weak (heading wording differs from the question),
            # keep everything relative to the best heading instead of deleting
            # the only relevant branch. The top title-ranked article always
            # keeps at least its best heading as the answer chapter.
            if best >= SECTION_DIRECT_MIN:
                threshold = SECTION_DIRECT_MIN
            else:
                threshold = max(0.0, best * LEVEL_SELECT_RATIO)
            chosen = [sid for sid, value in sorted(
                evaluated.items(), key=lambda item: (-item[1], by_id[item[0]].ordinal),
            ) if value >= threshold and (value > 0 or best <= 0)]
            if not chosen and not selected_ids and article_index == 0 and frontier:
                # The highest title-ranked article is the answer chapter: when
                # its headings do not repeat the query wording, keep its best
                # heading as the starting scope.
                fallback_sid = max(
                    frontier,
                    key=lambda sid: (heading_scores.get(sid, 0.0), -by_id[sid].ordinal),
                )
                evaluated[fallback_sid] = max(
                    evaluated.get(fallback_sid, 0.0),
                    heading_scores.get(fallback_sid, 0.0),
                )
                chosen = [fallback_sid]
            for sid in chosen:
                if sid not in selected_ids:
                    selected_ids.append(sid)
            combined_scores.update(evaluated)
            # Every child heading is evaluated at the next level with its full
            # parent path context, even when the generic parent heading itself
            # did not match the question wording. The child enters the
            # selection only on its own combined relevance (heading + its
            # paragraphs), so a relevant deep sub-heading is never hidden
            # behind an unremarkable parent.
            next_frontier = []
            for sid in frontier:
                for child in children.get(sid, ()):
                    if child not in next_frontier:
                        next_frontier.append(child)
            frontier = next_frontier
        if not selected_ids:
            continue
        article_trees[article.pk] = (article, sections, by_id, children)
        # Headings are ranked by their most relevant paragraphs (combined
        # score), never by document order alone.
        matching = sorted(
            ((combined_scores.get(sid, heading_scores.get(sid, 0.0)), sid)
             for sid in selected_ids),
            key=lambda item: (-item[0], by_id[item[1]].ordinal),
        )
        if max_subtrees_per_article and int(max_subtrees_per_article) > 0:
            matching = matching[:int(max_subtrees_per_article)]
        article_choices.append((article.pk, matching))

    # Unlimited by default: every relevant subtree selected above is kept. An
    # explicit positive total cap (legacy callers/tests) still guarantees a
    # representative subtree for the top-ranked articles first.
    article_order = {article.pk: idx for idx, article in enumerate(ranked_articles)}
    used = set()
    total_cap = int(max_total_subtrees or 0)
    if total_cap > 0:
        guarantee_slots = max(1, total_cap // 2)
        for article_pk, choices in article_choices[:guarantee_slots]:
            score, sid = choices[0]
            chosen_entries.append((score, article_pk, sid))
            used.add((article_pk, sid))
        remaining = []
        for article_pk, choices in article_choices:
            for score, sid in choices:
                if (article_pk, sid) not in used:
                    remaining.append((article_order.get(article_pk, 999), -score, sid, article_pk, score))
        remaining.sort(key=lambda item: (item[0], item[1], item[2]))
        capacity = total_cap - len(chosen_entries)
        for _order, _neg, _sid, article_pk, score in remaining[:max(0, capacity)]:
            chosen_entries.append((score, article_pk, _sid))
    else:
        for article_pk, choices in article_choices:
            for score, sid in choices:
                if (article_pk, sid) in used:
                    continue
                used.add((article_pk, sid))
                chosen_entries.append((score, article_pk, sid))
    chosen_entries.sort(key=lambda item: (article_order.get(item[1], 999), -item[0]))
    if not chosen_entries:
        return [], {"enabled": True, "articles": len(ranked_articles), "subtrees": 0, "paragraphs": 0, "selected": []}

    # Expand every winning root to its FULL subtree (all nested sub-subsections
    # and deeper levels) and load ALL eligible paragraphs without ordinal slicing.
    selected_section_ids = set()
    audit_items = []
    for score, article_pk, root_id in chosen_entries:
        article, sections, by_id, children = article_trees[article_pk]
        # P0: expand from the reconstructed section tree (``children`` built by
        # build_section_tree, including its heading_path fallback when stored
        # parent_id/hierarchy_known is incomplete). Expanding via raw
        # section.parent_id dropped every nested subsection on legacy snapshots.
        subtree_ids = set(_descendant_ids(root_id, children))
        for sid in subtree_ids:
            sec = by_id.get(sid)
            if sec is None:
                continue
            # Every descendant of a selected heading enters scope: once a
            # section is chosen, its background-labelled sub-paragraphs are
            # still part of that selected section (no hidden pruning).
            selected_section_ids.add(sid)
        root_sec = by_id[root_id]
        audit_items.append({
            "article_id": article.source_id,
            "title": article.title,
            "section": root_sec.heading,
            "path": list(root_sec.heading_path or ([root_sec.heading] if root_sec.heading else [])),
            "subtree_sections": len(subtree_ids),
            "score": round(score, 3),
        })

    if not selected_section_ids:
        return [], {"enabled": True, "articles": len(ranked_articles), "subtrees": 0, "paragraphs": 0, "selected": []}

    # A selected section is read as a whole: every paragraph inside it enters
    # scope, regardless of chunk numbering or exclusion reason (short dose
    # labels, complex tables, long prose). Only directory navigation rows are
    # not clinical content.
    qs = ReferenceParagraph.objects.filter(
        section_id__in=list(selected_section_ids),
    ).exclude(exclusion_reason="navigation").exclude(text__isnull=True).exclude(text="")
    if exclude_paragraph_ids:
        qs = qs.exclude(pk__in=list(exclude_paragraph_ids))
    rows = list(qs.select_related("article", "section").order_by("article_id", "section__ordinal", "ordinal"))

    # Every paragraph of every selected section gets its own score (including
    # descendants that were never a decision level of their own). This makes
    # the ranking paragraph-based instead of inheriting a section/article
    # score, and lets the most relevant paragraphs reach the writer first.
    for article_pk, block_scores in article_block_scores.items():
        if article_pk not in article_trees:
            continue
        missing_rows = [row for row in rows
                        if row.article_id == article_pk and row.pk not in paragraph_row_scores]
        if missing_rows:
            paragraph_row_scores.update(score_paragraph_rows(
                missing_rows, query, context=context, profile=profile,
                intent=intent, block_scores=block_scores,
            ))
    for row in rows:
        if row.pk not in paragraph_row_scores:
            paragraph_row_scores[row.pk] = paragraph_score(
                row.text, query, context=context, profile=profile, intent=intent,
            )

    # Article title rank is primary and paragraph relevance is second: every
    # paragraph of every selected section stays in scope, ordered so the most
    # relevant paragraphs are guaranteed first regardless of a fixed count.
    article_rank = {article.pk: idx for idx, article in enumerate(ranked_articles)}
    rows.sort(key=lambda row: (
        article_rank.get(row.article_id, 999),
        -round(paragraph_row_scores.get(row.pk, 0.0), 4),
        row.section.ordinal,
        row.ordinal,
    ))
    paragraph_scores_audit = {
        "P" + str(row.pk): round(paragraph_row_scores.get(row.pk, 0.0), 3)
        for row in rows
    }
    return rows, {
        "enabled": True,
        "articles": len(ranked_articles),
        "subtrees": len(audit_items),
        "subtree_sections": len(selected_section_ids),
        "paragraphs": len(rows),
        "selected": audit_items,
        "paragraph_scores": paragraph_scores_audit,
        "top_paragraph_ids": ["P" + str(row.pk) for row in rows[:24]],
    }
