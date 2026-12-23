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
import re

from django.db.models import Q

from apps.ai_lab import lexical
from apps.ai_lab.models import ReferenceParagraph, ReferenceSection
from . import regimens


def _weighted_conditions(profile):
    """Active conditions split into (primary, modifiers) preserving order.

    The first named condition is the question's primary disease; additional
    comorbid conditions are modifiers and must not outweigh it in title or
    section ranking. String rows are tolerated for legacy/unvalidated profiles.
    """
    active = []
    for row in (profile or {}).get("conditions", ()) or ():
        if isinstance(row, dict):
            if row.get("status") == "excluded" or not row.get("name"):
                continue
            active.append(str(row["name"]))
        elif isinstance(row, str) and row.strip():
            active.append(row.strip())
    if not active:
        return [], []
    return active[:1], active[1:]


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


def _requested_terms(query, profile=None):
    parts = [query or ""]
    if isinstance(profile, dict):
        parts.append(str(profile.get("focus") or ""))
        for row in profile.get("conditions", ()) or ():
            parts.append(row.get("name", "") if isinstance(row, dict) else str(row))
        for item in profile.get("medications", ()) or ():
            parts.append(str(item))
        for item in profile.get("constraints", ()) or ():
            parts.append(str(item))
    return set(lexical.tokens(" ".join(parts)))


def _requested_stems(query, profile=None):
    return {lexical.title_stem(token) for token in _requested_terms(query, profile)
            if token not in lexical.STOP_WORDS}


def _unrequested_disease_stems(text, asked_stems):
    """Disease terms in ``text`` whose stems were not asked about."""
    stems = set()
    for token in lexical.tokens(text or ""):
        if token.isdigit() or token in lexical.STOP_WORDS or token in QUALIFIER_FILLER:
            continue
        if not DISEASE_TERM.search(token):
            continue
        stem = lexical.title_stem(token)
        if stem not in asked_stems and stem not in {lexical.title_stem(word) for word in QUALIFIER_FILLER}:
            stems.add(stem)
    return stems


def unrequested_qualifier_penalty(text, query="", profile=None, *, intent="general"):
    """Penalty for an article/section title that adds an unrequested disease.

    Structural, not diabetes-specific: explicit patient-qualifier phrases
    ("in patients with ..."), "with <disease>" clauses, and disease terms in a
    title whose stems are absent from the question/profile all count.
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
    title_unrequested = _unrequested_disease_stems(lowered, asked_stems)
    if title_unrequested:
        penalty = max(penalty, min(16, 8 * len(title_unrequested)))
    return penalty


def unwanted_title_penalty(title, query="", profile=None, *, intent="general"):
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
    penalty += unrequested_qualifier_penalty(lowered, query, profile, intent=intent)
    therapy_intent = intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
    if therapy_intent and re.search(r"\b(?:diagnosis|diagnostic|epidemiology|pathogenesis)\b", lowered):
        if not PRIMARY_THERAPY_TITLE.search(lowered):
            penalty += 4
    return penalty


def article_title_score(title, query, *, context=None, profile=None, audience="general",
                        lookup_kind="topic", intent="general", concepts=()):
    """Numeric relevance score for an article title (higher is better).

    Raw title length is deliberately NOT a primary factor so a descriptive
    management article beats a short complication title.
    """
    lowered = (title or "").lower()
    title_words = set(lexical.tokens(lowered))
    title_stems = {lexical.title_stem(word) for word in title_words}
    score = 0.0

    # Flexible condition matching (token-order-independent + plural/singular).
    # The primary condition outweighs comorbid modifiers so an article titled
    # after a secondary condition cannot displace the main disease chapter.
    primary_conditions, modifier_conditions = _weighted_conditions(profile)
    for cond in primary_conditions:
        if regimens.condition_matches(cond, lowered):
            score += 24.0
        else:
            cond_stems = {lexical.title_stem(w) for w in lexical.tokens(cond) if w not in lexical.STOP_WORDS}
            if cond_stems:
                score += 10.0 * len(cond_stems & title_stems) / len(cond_stems)
    for cond in modifier_conditions:
        if regimens.condition_matches(cond, lowered):
            score += 14.0
        else:
            cond_stems = {lexical.title_stem(w) for w in lexical.tokens(cond) if w not in lexical.STOP_WORDS}
            if cond_stems:
                score += 6.0 * len(cond_stems & title_stems) / len(cond_stems)

    # Context/population alignment using context_words (pregestational/antenatal/
    # obstetric/maternal <-> pregnancy).
    if context is not None:
        matched_constraints = lexical.matching_constraints(lowered, context)
        score += 18.0 * len(matched_constraints)
        score += lexical.heading_score(title, [title], context)
        score += 12.0 * lexical.therapy_title_fit(title, context)
        if context.constraints and (primary_conditions or modifier_conditions) and matched_constraints:
            if any(regimens.condition_matches(cond, lowered)
                   for cond in (*primary_conditions, *modifier_conditions)):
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

    score -= unwanted_title_penalty(title, query, profile, intent=intent)
    return score


def rank_articles(articles, query, *, context=None, profile=None, audience="general",
                  lookup_kind="topic", intent="general", preferred=(), limit=16):
    """Rank article objects by clinical title relevance and return up to ``limit``."""
    preferred = set(preferred)
    concepts = _requested_stems(query, profile)

    def sort_key(article):
        score = article_title_score(
            article.title, query, context=context, profile=profile,
            audience=audience, lookup_kind=lookup_kind, intent=intent, concepts=concepts,
        )
        return (
            -round(score, 4),
            # The planner's preferred list breaks ties between comparable
            # titles; it must not lift a weakly matching article above one
            # whose title actually matches the question's condition/context.
            article.source_id not in preferred,
            len(article.title),
            article.source_id,
        )

    ranked = sorted(articles, key=sort_key)
    return ranked[:max(1, limit)] if limit else ranked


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


def score_article_sections(article, sections, query, *, context, chunks=(),
                           chunk_scores=None, paragraphs_to_section=None,
                           profile=None, audience="general", lookup_kind="topic",
                           intent="general"):
    """Score every section node of an article from its own heading and path.

    Returns ``(scored, by_id, children)`` where ``scored`` contains every
    section sorted by direct heading relevance. Chunk scores contribute only a
    bounded tiebreak (``CHUNK_TIEBREAK_WEIGHT``); ancestors are not boosted by
    their children, so a specific sub-heading is never masked by a generic
    parent and a low-relevance branch is never pulled in by a chunk hit.
    """
    if not sections:
        return [], {}, {}
    by_id, children, _roots = build_section_tree(sections)
    therapy_intent = (intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
                      or lexical.regimen_evidence(profile))
    primary_conditions, modifier_conditions = _weighted_conditions(profile)
    def _stems(names):
        groups = [
            frozenset(lexical.title_stem(word) for word in lexical.tokens(cond)
                      if word not in lexical.STOP_WORDS and not word.isdigit())
            for cond in names
        ]
        return [group for group in groups if group]
    primary_condition_stems = _stems(primary_conditions)
    modifier_condition_stems = _stems(modifier_conditions)
    condition_stems = [*primary_condition_stems, *modifier_condition_stems]
    conditions = [*primary_conditions, *modifier_conditions]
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
            primary_hit = any(regimens.condition_matches(cond, path_text)
                              for cond in primary_conditions)
            modifier_hit = any(regimens.condition_matches(cond, path_text)
                               for cond in modifier_conditions)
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
    # exactly the relevance of its own heading/path. Selection walks the tree
    # from the title-ranked article down and takes every matching node.
    ranked = sorted(
        ((direct_scores[s.pk], s.ordinal, s.pk) for s in sections),
        key=lambda item: (-item[0], item[1]),
    )
    return [(score, sid) for score, _ord, sid in ranked], by_id, children


PEDIATRIC_TITLE = re.compile(r"\b(?:pediatric|paediatric|children|child|infants?|neonat\w*)\b", re.I)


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
                            max_subtrees_per_article=0, max_total_subtrees=0,
                            exclude_paragraph_ids=()):
    """Select every matching section heading across the top articles and load ALL paragraphs.

    Selection is strictly title -> section -> subsection -> ... : articles are
    ordered by clinical title relevance, each matching heading at any depth is
    selected directly from its own heading score (no ancestor flattening, no
    score floor, and no implicit per-article/total cap; ``0`` means unlimited for
    compatibility with callers that still pass an explicit positive cap), and
    every selected node is expanded to its full subtree. Returns ``(rows,
    audit)`` where ``rows`` are ``ReferenceParagraph`` instances ordered by
    article priority and source order. Every paragraph of a selected section
    enters scope (all exclusion reasons except ``navigation``), including short
    dose labels, complex tables and long prose.
    """
    if not articles:
        return [], {"enabled": True, "articles": 0, "subtrees": 0, "paragraphs": 0, "selected": []}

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

    ranked_articles = rank_articles(
        filtered_articles, query, context=context, profile=profile,
        audience=audience, lookup_kind=lookup_kind, intent=intent,
        limit=len(filtered_articles),
    )
    # Title relevance gates article participation: an article whose title does
    # not match the question's condition/context at all (for example a drug
    # monograph pulled in only by a chunk cosine hit) must not inject its own
    # headings into the scope. If no title scores positively, keep the single
    # best title-ranked article so the question still has a starting chapter.
    concepts = _requested_stems(query, profile)
    title_scores = {
        article.source_id: article_title_score(
            article.title, query, context=context, profile=profile,
            audience=audience, lookup_kind=lookup_kind, intent=intent, concepts=concepts,
        )
        for article in ranked_articles
    }
    relevant_articles = [
        article for article in ranked_articles if title_scores.get(article.source_id, 0.0) > 0
    ]
    if not relevant_articles and ranked_articles:
        relevant_articles = ranked_articles[:1]
    ranked_articles = relevant_articles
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
        article_trees[article.pk] = (article, sections, by_id, children)
        # Every matching heading is selected at its own level: a sub-heading,
        # sub-sub-heading or deeper section is never replaced by its generic
        # ancestor and never dropped by a relative score floor.
        matching = [(score, sid) for score, sid in scored if score >= SECTION_DIRECT_MIN]
        if not matching and article_index == 0:
            # The highest title-ranked article is the answer chapter. When its
            # headings do not repeat the query wording, keep its best heading
            # (or its first section) as the starting scope.
            matching = [scored[0]] if scored else [(0.0, sections[0].pk)]
        if not matching:
            continue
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
    section_score_map = {}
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
            if sid not in section_score_map or score > section_score_map[sid]:
                section_score_map[sid] = score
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

    # Article title rank is primary; inside an article, section relevance then
    # exact source order keeps every paragraph of every selected section.
    article_rank = {article.pk: idx for idx, article in enumerate(ranked_articles)}
    rows.sort(key=lambda row: (
        article_rank.get(row.article_id, 999),
        -round(section_score_map.get(row.section_id, 0.0), 2),
        row.section.ordinal,
        row.ordinal,
    ))
    return rows, {
        "enabled": True,
        "articles": len(ranked_articles),
        "subtrees": len(audit_items),
        "subtree_sections": len(selected_section_ids),
        "paragraphs": len(rows),
        "selected": audit_items,
    }
