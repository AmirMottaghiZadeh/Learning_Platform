"""Question-focused original paragraphs, without an additional model request."""
import re
from dataclasses import replace

from django.conf import settings

from apps.ai_lab import lexical
from .chunking import token_count


FOCUS_VERSION = 4
BACKGROUND = re.compile(r"\b(?:epidemiology|etiology|aetiology|pathogenesis|pathophysiology|historical background|definition|diagnosis|diagnostic evaluation)\b", re.I)
NON_DRUG = re.compile(r"\b(?:nonpharmacologic\w*|non[ -]drug|behavioral (?:therapy|treatment|interventions)|psychotherapy|surgical treatment)\b", re.I)
RECOMMENDATION = re.compile(
    r"\bwe (?:recommend|suggest|prefer|use|initiate|start|prioritize|choose|select|treat|administer)\b"
    r"|\b(?:first[ -]line|initial|preferred)\s+(?:treatment|therapy|medications?|options?|agents?|drugs?|"
    r"antidepressants?|antipsychotics?|antibiotics?|antiseizure\w*|antiepileptic\w*|monotherapy|regimens?)\b"
    r"|\btreatment of choice\b"
    r"|\b(?:is|are)\s+(?:first[ -]line|preferred|recommended|indicated|used|considered)\b"
    r"|\b(?:typically|usually)\s+(?:use|initiate|start|treat|first[ -]line)\b",
    re.I)
THERAPY_TEXT = re.compile(r"\b(?:we (?:recommend|suggest|use|prefer)|treatment|therapy|therapies|antibiotic|antimicrobial|myringotomy|surgical|surgery|dose|dosing|dosage|regimen)\b|\d\s*(?:mg|mcg|g|mL)\b", re.I)
DIAGNOSIS_TEXT = re.compile(r"\b(?:differential|distinguish\w*|differentiat\w*|diagnos\w*|clinical (?:features|manifestations|criteria|presentation)|otoscop\w*|tympanometr\w*|symptoms?|signs?|physical examination|findings?|criteria)\b", re.I)
NON_DIAGNOSTIC_HEADING = re.compile(
    r"\b(?:procedure|technique|equipment|society guideline|guideline links?|references?|"
    r"information for patients|patient education|acknowledg\w*|epidemiology|microbiology|"
    r"pathophysiology|pathogenesis|etiology|aetiology|definition|complications?|prognosis)\b", re.I)
CROSS_REFERENCE = re.compile(r"^\s*(?:[●•\-–*]\s*)?\(?See\s+[\"'“]", re.I)
GENERIC_CONDITION_WORDS = frozenset({
    "acute", "chronic", "severe", "mild", "disease", "disorder", "syndrome", "infection",
    "adult", "adults", "children", "child", "pediatric", "paediatric",
})
DOSE_NUMBER = re.compile(lexical.DOSE_NUMBER_PATTERN, re.I)
DURATION = re.compile(r"\bduration\b|\bcontinue (?:therapy|treatment)\b|\bfor (?:\d+|one|two|three|four|six|eight|twelve) (?:days?|weeks?|months?)\b", re.I)
RESTRICTION = re.compile(r"\b(?:avoid|contraindicat\w*|restrict\w*|caution|must not|should not|do not|not recommended|unless|except)\b", re.I)
QUALIFIER = re.compile(RESTRICTION.pattern + r"|\b(?:monitor\w*|maximum|titrate|titration)\b", re.I)
DEPENDENT = re.compile(r"^\s*(?:[-•]\s*)?(?:however\b|unless\b|except\b|only\b|note\b|caution\b|do not\b|avoid\b|this (?:dose|regimen|recommendation|treatment|approach|drug|medication)\b|these (?:doses|patients|recommendations|restrictions)\b|the (?:above|following)\b)", re.I)


def section_key(passage):
    return passage.article_id, passage.target.get("params", {}).get("sectionId"), tuple(passage.heading_path) or (passage.section,)


def condition_groups(question_profile):
    """Named conditions of a comparative question, normalized to lexical words."""
    groups = []
    for row in (question_profile or {}).get("conditions", ()) or ():
        if isinstance(row, dict):
            if row.get("status") == "excluded":
                continue
            name = row.get("name") or ""
        else:
            name = row
        words = frozenset(word for word in lexical.tokens(str(name))
                          if word not in lexical.STOP_WORDS and word not in GENERIC_CONDITION_WORDS)
        if words and words not in groups:
            groups.append(words)
    return groups


def condition_stems(groups):
    return [frozenset(lexical.title_stem(word) for word in group) for group in groups]


CONDITION_QUALIFIERS = frozenset({"type", "types", "stage", "stages", "grade", "grades", "class", "level", "step"})


def condition_core_stems(question_profile):
    """Stems that identify each condition once subtype/stage qualifiers are removed.

    A combined article title can say "diabetes mellitus" without the question's
    "type 2" wording; the condition core still matches it. Full condition groups
    stay intact for comparative/differential fairness.
    """
    groups = condition_groups(question_profile)
    result = []
    for group in groups:
        core = frozenset(lexical.title_stem(word) for word in group
                         if word not in CONDITION_QUALIFIERS and not word.isdigit())
        # A severity/stage label ("stage 2") is a qualifier, not a comorbid condition.
        if core:
            result.append(core)
    return result


def primary_condition_stems(question_profile):
    """Core stems of the primary (first active) reported condition."""
    if not question_profile:
        return []
    groups = condition_groups(question_profile)
    if not groups:
        return []
    core = frozenset(lexical.title_stem(word) for word in groups[0]
                     if word not in CONDITION_QUALIFIERS and not word.isdigit())
    return [core] if core else []


def modifier_condition_stems(question_profile):
    """Secondary/comorbid conditions treated as clinical modifiers, never primary
    article overrides (e.g. hyperlipidemia in a pregnant diabetic patient)."""
    if not question_profile:
        return []
    groups = condition_groups(question_profile)
    if len(groups) < 2:
        return []
    qualifiers = CONDITION_QUALIFIERS
    result = []
    for group in groups[1:]:
        core = frozenset(lexical.title_stem(word) for word in group
                         if word not in qualifiers and not word.isdigit())
        if core:
            result.append(core)
    return result


def joint_condition_stems(question_profile):
    """Comorbid conditions are now treated as modifiers rather than forcing a
    joint-condition article to displace the primary condition/population scope.
    Retained returning ``[]`` so existing callers degrade safely."""
    return []


def joint_article_ids(passages, stems):
    """Articles whose title covers every condition in a joint-condition question."""
    if not stems:
        return set()
    return {passage.article_id for passage in passages
            if passage.article_id and all(group <= title_stems(passage) for group in stems)}


def context_article_ids(passages, question_profile, *, query="", intent="general"):
    """Articles whose title names a named condition and the requested context
    (pregnancy/renal/pediatric/…), excluding patient-education handouts and
    unrequested acute-complication titles (e.g. DKA for general diabetes care)."""
    if not question_profile or not question_profile.get("constraints"):
        return set()
    from apps.ai_lab import lexical
    from . import hierarchy, regimens
    canon = set()
    for constraint in question_profile.get("constraints", ()):
        canon |= set(lexical.context_words(str(constraint))) & set(lexical.CONTEXT_SYNONYMS)
    conditions = [
        str(row.get("name", "") if isinstance(row, dict) else row)
        for row in question_profile.get("conditions", ())
        if not (isinstance(row, dict) and row.get("status") == "excluded")
    ]
    conditions = [name for name in conditions if name.strip()]
    if not canon or not conditions:
        return set()
    effective_intent = intent if intent != "general" else (
        (question_profile.get("objectives") or ["general"])[0]
    )
    found = set()
    seen_titles = {}
    for passage in passages:
        if not passage.article_id:
            continue
        title = passage.title or ""
        if passage.article_id in seen_titles:
            continue
        seen_titles[passage.article_id] = title
        if "patient education" in title.lower():
            continue
        if hierarchy.unwanted_title_penalty(title, query, question_profile, intent=effective_intent) > 0:
            continue
        if canon <= lexical.context_words(title) and any(
                regimens.condition_matches(cond, title) for cond in conditions):
            found.add(passage.article_id)
    return found


def passage_stems(passage):
    return {lexical.title_stem(word) for word in lexical.tokens(" ".join((
        passage.title, passage.section, *passage.heading_path, passage.text)))}


def title_stems(passage):
    return {lexical.title_stem(word) for word in lexical.tokens(passage.title)}


def _identity(passage):
    return (section_key(passage), passage.content_hash,
            tuple((label.get("quote"), label.get("source_anchor")) for label in passage.context),
            re.sub(r"\s+", " ", passage.text).strip())


class RetentionIndex:
    """Precomputed adjacency/relations for repeated passage retention.

    Build once for a passage list and call ``retain`` for each candidate. The
    previous per-candidate ``retain_with_context`` call rebuilt every section
    group and rescanned all passages (O(N^2) over thousands of candidates in
    ``_admit_evidence``); this keeps the exact same closure semantics in
    O(local attachment group) time.
    """

    def __init__(self, passages, *, protected=()):
        self.passages = list(passages)
        self.by_id = {passage.id: passage for passage in self.passages}
        self.order = {passage.id: index for index, passage in enumerate(self.passages)}
        self.protected = set(protected or ())
        self._adjacent = {}
        groups = {}
        for passage in self.passages:
            if passage.ordinal is not None:
                groups.setdefault(section_key(passage), []).append(passage)
        for group in groups.values():
            group.sort(key=lambda passage: passage.ordinal)
            for left, right in zip(group, group[1:]):
                labels = {label.get("ordinal") for passage in (left, right) for label in passage.context}
                gap = right.ordinal - left.ordinal
                if not 1 <= gap <= 5 or any(
                        ordinal not in labels for ordinal in range(left.ordinal + 1, right.ordinal)):
                    continue
                if DEPENDENT.search(right.text or "") or QUALIFIER.search(right.text or ""):
                    self._adjacent.setdefault(left.id, set()).add(right.id)
                if DEPENDENT.search(left.text or "") or QUALIFIER.search(left.text or ""):
                    self._adjacent.setdefault(right.id, set()).add(left.id)
        self._cache = {}

    def _raw_closure(self, identifier):
        selected, pending = {identifier}, [identifier]
        while pending:
            current = pending.pop()
            passage = self.by_id.get(current)
            if passage is None:
                continue
            for relation in passage.relations:
                parent = relation.get("source_id")
                if parent in self.by_id and parent not in selected:
                    selected.add(parent)
                    pending.append(parent)
            for neighbor in self._adjacent.get(current, ()):
                if neighbor not in selected:
                    selected.add(neighbor)
                    pending.append(neighbor)
        return selected

    def retain(self, identifiers):
        selected = set()
        for identifier in identifiers:
            if identifier not in self._cache:
                self._cache[identifier] = self._raw_closure(identifier)
            selected.update(self._cache[identifier])
        while True:
            broken = set()
            for identifier in selected:
                passage = self.by_id.get(identifier)
                if passage is None or passage.id in self.protected or not passage.relations:
                    continue
                if not any(relation["source_id"] in selected for relation in passage.relations):
                    broken.add(passage.id)
            if not broken:
                break
            selected -= broken
        return [self.by_id[identifier] for identifier in sorted(
            selected, key=lambda item: self.order.get(item, len(self.passages)))
            if identifier in self.by_id]


def retain_with_context(passages, identifiers, *, protected=()):
    """Keep adjacent source qualifications together with their cited evidence.

    Only source ordinals and original short labels may bridge paragraphs;
    neither retrieval rank nor paragraph-ID proximity proves adjacency.
    ``protected`` identifiers belong to a selected hierarchical section and
    are never removed as "broken" linked evidence: every paragraph of a
    selected section stays in scope.
    """
    return RetentionIndex(passages, protected=protected).retain(identifiers)


def seed_passages(passages, question, query, *, lookup_kind="topic", audience="general",
                  intent="general", keywords=(), question_profile=None, limit=16):
    """Pick representative paragraphs for source-context link expansion.

    The expansion only needs enough anchors to follow the source's own links;
    it must not pre-prune the evidence the writer will receive. Keep at most a
    few paragraphs from each section, ranked by relevance.
    """
    context = lexical.search_context(question or query, [query], lookup_kind=lookup_kind,
        audience=audience, intent=intent, keywords=keywords, question_profile=question_profile)
    joint_ids = joint_article_ids(passages, joint_condition_stems(question_profile))
    context_ids = context_article_ids(passages, question_profile, query=query, intent=intent)
    rows = []
    for position, passage in enumerate(passages):
        if passage.media:
            continue
        score = (lexical.heading_score(passage.section, passage.heading_path, context)
                 + lexical.text_score(passage.text, context)
                 + 12 * len(lexical.matching_constraints(
                     " ".join((" > ".join(passage.heading_path) or passage.section, passage.text)), context))
                 + 6 * lexical.therapy_title_fit(passage.title, context)
                 + (18 if passage.article_id in joint_ids else 0)
                 + (18 if passage.article_id in context_ids else 0))
        rows.append((score, position, passage))
    rows.sort(key=lambda row: (-row[0], row[1]))
    # A crowd of higher-scoring monographs ("X: Drug information") must not
    # fill every seed slot: the topic paragraph that names the recommended
    # drugs is what the dose sweep reads to decide which monographs to open.
    # Keep the full seed budget for monographs only after topic passages.
    rows.sort(key=lambda row: "drug information" in (row[2].title or "").lower())
    per_section, chosen = {}, []
    for _, _, passage in rows:
        key = section_key(passage)
        if per_section.get(key, 0) >= 2:
            continue
        per_section[key] = per_section.get(key, 0) + 1
        chosen.append(passage)
        if len(chosen) >= max(1, limit):
            break
    return chosen


def focus_passages(passages, question, query, *, lookup_kind="topic", audience="general", intent="general", keywords=(), question_profile=None, regimen_roles=None, subtree_ids=None, vector_scores=None, paragraph_scores=None, regimen_drug_order=None):
    """Rank relevance, retain required roles and prune whole original paragraphs.

    When real ``vector_scores`` ({passage.id: cosine_similarity}) are supplied,
    ranking and selection are vector-driven without arbitrary count caps or
    manual regex bonuses overriding semantic similarity. Winning hierarchical
    ``subtree_ids`` and attached source qualifications are always preserved.
    No sentence, dose, negation, source label or anchor is rewritten.
    """
    before_tokens = sum(token_count(passage.text) for passage in passages)
    if not settings.AI_LAB_HYBRID_EVIDENCE_FOCUS:
        return passages, {"version": FOCUS_VERSION, "enabled": False, "input_passages": len(passages),
                          "selected_passages": len(passages), "input_text_tokens": before_tokens,
                          "selected_text_tokens": before_tokens, "duplicate_passages": 0, "off_scope_passages": 0}
    context = lexical.search_context(question, [query], lookup_kind=lookup_kind,
        audience=audience, intent=intent, keywords=keywords, question_profile=question_profile)
    # Vector-driven path (Phase 2): rank purely by real cosine similarity while
    # respecting duplicates, first-line preference, full winning subtrees, and context links.
    if vector_scores and any(float(vector_scores.get(p.id, 0.0) or 0.0) > 0 for p in passages):
        seen, duplicates, off_scope, kept = set(), 0, 0, []
        for position, passage in enumerate(passages):
            identity = _identity(passage)
            if identity in seen:
                # A winning section subtree is scoped in full: an identical
                # paragraph at another position in the same subtree must not
                # disappear from the writer input through identity dedupe.
                if not (subtree_ids and passage.id in subtree_ids):
                    duplicates += 1
                    continue
            seen.add(identity)
            sim = float(vector_scores.get(passage.id, 0.0) or 0.0)
            kept.append((sim, position, passage))
        kept.sort(key=lambda row: (-row[0], row[1]))
        min_sim = float(getattr(settings, "AI_LAB_HYBRID_MIN_SIMILARITY", 0.0) or 0.0)
        # P0: the relative threshold is per article, not one global best. A
        # high-similarity monograph paragraph used to raise the threshold for
        # every other article and delete the correct article's treatment
        # paragraphs. Each article is compared to its own best.
        article_best = {}
        for sim, _pos, passage in kept:
            aid = passage.article_id or passage.id
            article_best[aid] = max(article_best.get(aid, 0.0), sim)
        therapy = (intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
                   or lexical.regimen_evidence(question_profile))
        selected = set()
        for sim, _pos, passage in kept:
            aid = passage.article_id or passage.id
            reference = article_best.get(aid, 0.0)
            threshold_i = max(min_sim, reference * 0.7) if reference > 0.0 else min_sim
            roles = set()
            regimen = set(regimen_roles.get(passage.id, ())) if regimen_roles else set()
            if therapy:
                if RECOMMENDATION.search(passage.text or ""):
                    roles.add("recommendation")
                if DOSE_NUMBER.search(passage.text or "") or re.search(
                        lexical.REGIMEN_HEADING, " > ".join(passage.heading_path or (passage.section,)), re.I):
                    roles.add("regimen")
                if RESTRICTION.search(passage.text or ""):
                    roles.add("restriction")
                if re.search(r"\bmonitor\w*\b", passage.text or "", re.I):
                    roles.add("monitoring")
                if DURATION.search(passage.text or ""):
                    roles.add("duration")
                if re.search(r"\b(?:target|goal)\b.*\d", passage.text or "", re.I):
                    roles.add("treatment_goal")
            if (subtree_ids and passage.id in subtree_ids) or passage.media:
                selected.add(passage.id)
            elif sim >= threshold_i or (therapy and roles and sim >= max(min_sim, reference * 0.5)):
                # Required treatment roles stay even when a nearby paragraph
                # (or another article) has a higher cosine similarity.
                selected.add(passage.id)
            elif regimen:
                # A dose block opened by the source-context dose sweep has no
                # chunk of its own and therefore no cosine score.  It was
                # selected because it carries the asked drug's regimen; dropping
                # it here (and re-opening it later under a smaller budget) is
                # what lost the first-line monographs.
                selected.add(passage.id)
        # Keep the two best paragraphs of every article (above the explicit
        # minimum similarity) so a correct article is represented fairly.
        per_article = {}
        for sim, _pos, passage in kept:
            if sim < min_sim:
                continue
            per_article.setdefault(passage.article_id or passage.id, []).append(passage.id)
        for identifiers in per_article.values():
            selected.update(identifiers[:2])
        threshold = min(
            (max(min_sim, article_best.get(aid, 0.0) * 0.7) for aid in article_best),
            default=min_sim,
        ) if article_best else min_sim
        if not selected and kept:
            selected.add(kept[0][2].id)
        # Phase A: enforce the evidence-passage ceiling in the vector path too.
        # Winning subtree passages are protected from pruning, so without this
        # cap focus kept ~99% of every hierarchy paragraph.
        maximum = int(getattr(settings, "AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES", 0) or 0)
        if maximum > 0 and len(selected) > maximum:
            must_keep = set(subtree_ids or ()) | set(regimen_roles or {})
            drug_order = {
                str(name).strip().lower(): index
                for index, name in enumerate(regimen_drug_order or ())
            }

            def first_line_dose(passage):
                roles = (regimen_roles or {}).get(passage.id) or ()
                return any(
                    part == "amount" and drug_order.get(str(drug).strip().lower(), 99) < 2
                    for drug, part in roles
                )

            def cap_key(passage):
                hierarchy_score = float((paragraph_scores or {}).get(passage.id, 0.0) or 0.0)
                sim = float(vector_scores.get(passage.id, 0.0) or 0.0)
                if passage.media or first_line_dose(passage):
                    group = 0
                elif passage.id in must_keep:
                    group = 1
                else:
                    group = 2
                return (
                    group,
                    -(hierarchy_score if hierarchy_score > 0 else sim),
                    -sim,
                )
            ranked_selected = sorted(
                (passage for _sim, _pos, passage in kept if passage.id in selected),
                key=cap_key,
            )
            selected = {passage.id for passage in ranked_selected[:maximum]}
        focused = retain_with_context([row[2] for row in kept], selected,
                                      protected=subtree_ids or ())
        after_tokens = sum(token_count(passage.text) for passage in focused)
        return focused, {
            "version": FOCUS_VERSION, "enabled": True, "mode": "vector",
            "similarity_threshold": round(threshold, 4),
            "per_article_threshold": True,
            "input_passages": len(passages), "selected_passages": len(focused),
            "target_passages": len(focused), "enumerative": lexical.enumerative(question, query, question_profile),
            "input_text_tokens": before_tokens, "selected_text_tokens": after_tokens,
            "duplicate_passages": duplicates, "off_scope_passages": off_scope,
        }
    if "adverse_effects" in context.intents and re.search(r"\b(?:important|major|serious|significant)\b", query, re.I):
        context = replace(context, aspects=tuple(dict.fromkeys([*context.aspects, "important"])))
    therapy_intents = {"treatment", "drug_therapy", "dose", "renal_dose"}
    therapy = (intent in therapy_intents or context.first_line_regimen
               or lexical.regimen_evidence(question_profile)
               or (intent == "general" and bool(therapy_intents & set(context.intents))))
    specific = set(context.intents) - {"general"}
    enumerative = lexical.enumerative(question, query, question_profile)
    maximum = max(1, min(48, settings.AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES))
    target = maximum if enumerative else min(maximum, 12 if therapy or len(specific) > 1 else 8 if not specific else 6)
    groups = condition_groups(question_profile)
    comparative = len(groups) > 1 and bool({"diagnosis", "differential", "comparison"} & specific)
    if comparative:
        # A comparative answer needs characteristic evidence for every named
        # condition, not only the two highest-scoring articles.
        target = max(target, min(maximum, 5 * len(groups)))
    group_stems = condition_stems(groups)
    joint_stems = joint_condition_stems(question_profile)
    joint_ids = joint_article_ids(passages, joint_stems)
    context_ids = context_article_ids(passages, question_profile, query=query, intent=intent)
    diagnostic_only = bool({"diagnosis", "differential"} & specific) and not therapy

    rows, seen, duplicates, off_scope = [], set(), 0, 0
    for position, passage in enumerate(passages):
        identity = _identity(passage)
        if identity in seen:
            if not (subtree_ids and passage.id in subtree_ids):
                duplicates += 1
                continue
        seen.add(identity)
        path = " > ".join(passage.heading_path) or passage.section
        path = path.lower()
        wanted_heading = any(re.search(lexical.INTENTS[name][1], path, re.I) for name in specific)
        roles = set()
        if therapy:
            if RECOMMENDATION.search(passage.text):
                roles.add("recommendation")
            if DOSE_NUMBER.search(passage.text) or (re.search(lexical.REGIMEN_HEADING,path,re.I)
                    and re.search(lexical.REGIMEN_NUMBER,passage.text,re.I)):
                roles.add("regimen")
            if RESTRICTION.search(passage.text):
                roles.add("restriction")
            if re.search(r"\bmonitor\w*\b", passage.text, re.I):
                roles.add("monitoring")
            if DURATION.search(passage.text):
                roles.add("duration")
            if re.search(r"\b(?:target|goal)\b.*\d", passage.text, re.I):
                roles.add("treatment_goal")
        # Only exclude clearly unrelated headings for a specific request.
        # Semantic/tag-only matches with an unfamiliar heading remain eligible.
        # A combined heading ("Diagnosis and management") is not background:
        # rank it down instead of deleting the paragraph, because the source
        # often puts the recommendation under exactly that heading.
        penalty = 0
        if (specific and not ({"diagnosis", "differential", "mechanism"} & specific)
                and BACKGROUND.search(path) and not wanted_heading
                and not (roles & {"recommendation", "restriction"})):
            penalty += 6
        if ("drug_therapy" in specific and "comparison" not in specific
                and NON_DRUG.search(path) and not (roles & {"regimen", "restriction"})):
            penalty += 4
        aspect_bonus = 0
        if diagnostic_only:
            if THERAPY_TEXT.search(passage.text):
                penalty += 4
            if DIAGNOSIS_TEXT.search(passage.text):
                aspect_bonus += 3
            if NON_DIAGNOSTIC_HEADING.search(path):
                penalty += 6
            if CROSS_REFERENCE.match(passage.text or ""):
                penalty += 10
        score = (lexical.heading_score(passage.section, passage.heading_path, context)
                 + 2 * lexical.text_score(passage.text, context) + 4 * len(roles)
                 + 4 * lexical.text_score(" ".join(label["quote"] for label in passage.context[-2:]), context)
                 + aspect_bonus - penalty + (18 if passage.article_id in joint_ids else 0)
                 + (18 if passage.article_id in context_ids else 0))
        labels = " ".join(label["quote"] for label in passage.context[-2:])
        scope = lexical.matching_constraints(" ".join((path, labels, passage.text)), context)
        score += 12 * len(scope) + 6 * lexical.therapy_title_fit(passage.title, context)
        rows.append((passage, score, roles, position))
    rows.sort(key=lambda row: (-row[1], row[3]))
    selected = set()
    if rows:
        threshold = rows[0][1] * .35
        # A short dose line scores low on its own but carries a requested role;
        # a linear threshold used to delete exactly the regimen paragraph.
        eligible = [row for row in rows if row[1] >= threshold or row[2]]
        # For a comorbidity treatment question, the combined-condition
        # article carries the strategy's branches (stage/severity, drug
        # selection, comorbidities, summary). Reserve its distinct branch
        # paragraphs before incidental articles and monographs fill the writer
        # input; a branch heading may span two chunks (a long summary).
        if joint_ids and therapy:
            branch_counts = {}
            joint_limit = min(maximum, max(6, target))
            joint_chosen = 0
            for passage, _, roles, _ in rows:
                if passage.article_id not in joint_ids or passage.media:
                    continue
                branch = tuple(passage.heading_path) or (passage.section,)
                path = " > ".join(branch)
                if (branch_counts.get(branch, 0) >= 2
                        or (re.search(r"\b(?:introduction|epidemiology|pathogenesis|pathophysiology|"
                                      r"etiology|aetiology|definition|society guideline|references?|"
                                      r"acknowledg\w*|prognosis|complication)\b", path, re.I)
                            and not roles)):
                    continue
                branch_counts[branch] = branch_counts.get(branch, 0) + 1
                selected.add(passage.id)
                joint_chosen += 1
                if joint_chosen >= joint_limit:
                    break
        if context_ids and therapy:
            branch_counts = {}
            context_limit = min(maximum, max(6, target))
            context_chosen = 0
            candidates = []
            for row in rows:
                passage, _, roles, _ = row
                if passage.article_id not in context_ids or passage.media:
                    continue
                branch = tuple(passage.heading_path) or (passage.section,)
                path = " > ".join(branch)
                if (re.search(r"\b(?:introduction|epidemiology|pathogenesis|pathophysiology|"
                              r"etiology|aetiology|definition|society guideline|references?|"
                              r"acknowledg\w*|prognosis|complication)\b", path, re.I)
                        and not roles):
                    continue
                candidates.append(row)
            # First cover every major treatment branch (section + first
            # subsection) — e.g. noninsulin drugs beside insulin — preferring
            # a paragraph that carries a recommendation or a dose. Then fill
            # the remaining context slots with at most two chunks per path.
            # Cover every major treatment branch (section + first subsection)
            # — e.g. noninsulin drugs beside insulin — preferring a paragraph
            # that mentions the named condition and carries a dose or a
            # recommendation. One dose-bearing paragraph per branch is kept
            # even when a branch has many recommendation paragraphs.
            condition_phrases = [
                str(row.get("name", "") if isinstance(row, dict) else row).strip().lower()
                for row in (question_profile or {}).get("conditions", ())
                if (isinstance(row, dict) and row.get("status") != "excluded") or isinstance(row, str)
            ]
            condition_phrases = [phrase for phrase in condition_phrases if phrase]

            def row_rank(row):
                passage, score, roles, _ = row
                text = (passage.text or "").lower()
                condition_hit = any(phrase in text for phrase in condition_phrases)
                dose_hit = bool(DOSE_NUMBER.search(text))
                role_hit = bool(roles or RECOMMENDATION.search(text))
                return (condition_hit and dose_hit, dose_hit, condition_hit, role_hit, score)

            groups = {}
            for row in candidates:
                passage = row[0]
                key = tuple(passage.heading_path[:2]) or (passage.section,)
                groups.setdefault(key, []).append(row)
            ordered_groups = [
                sorted(group_rows, key=row_rank, reverse=True)
                for _, group_rows in sorted(groups.items(),
                    key=lambda item: max(row_rank(row) for row in item[1]), reverse=True)
            ]
            for group_rows in ordered_groups:
                if context_chosen >= context_limit:
                    break
                passage = group_rows[0][0]
                branch = tuple(passage.heading_path) or (passage.section,)
                if branch_counts.get(branch, 0) >= 2:
                    continue
                branch_counts[branch] = branch_counts.get(branch, 0) + 1
                selected.add(passage.id)
                context_chosen += 1
            for group_rows in ordered_groups:
                if context_chosen >= context_limit:
                    break
                for row in group_rows:
                    passage = row[0]
                    if passage.id in selected:
                        continue
                    branch = tuple(passage.heading_path) or (passage.section,)
                    if branch_counts.get(branch, 0) >= 2:
                        continue
                    branch_counts[branch] = branch_counts.get(branch, 0) + 1
                    selected.add(passage.id)
                    context_chosen += 1
                    break
            for row in candidates:
                if context_chosen >= context_limit:
                    break
                passage, _, _, _ = row
                if passage.id in selected:
                    continue
                branch = tuple(passage.heading_path) or (passage.section,)
                if branch_counts.get(branch, 0) >= 3:
                    continue
                branch_counts[branch] = branch_counts.get(branch, 0) + 1
                selected.add(passage.id)
                context_chosen += 1
        # A retrieved article's own best paragraph is evidence even when the
        # lexical score underrates a synonym-titled source ("Drugs used for
        # hypertensive emergencies" for a stroke question). Keep one
        # representative from the leading articles before filling by score.
        leading_articles = list(dict.fromkeys(
            passage.article_id for passage in passages if not passage.media))[:6]
        best_by_article = {}
        for row in rows:
            article = row[0].article_id
            if article in leading_articles and article not in best_by_article:
                best_by_article[article] = row[0]
        for article in leading_articles:
            passage = best_by_article.get(article)
            if passage is not None and len(selected) < target:
                selected.add(passage.id)
        # A comparative question names several conditions; one condition's
        # article (or one long subsection) must not take every writer slot.
        # Reserve the strongest evidence for each stated condition first.
        if len(group_stems) > 1:
            per_condition = max(2, min(4, max(1, target // len(group_stems))))
            for stems in group_stems:
                primary, secondary = [], []
                for passage, _, _, _ in rows:
                    if not stems <= passage_stems(passage):
                        continue
                    if stems <= title_stems(passage):
                        primary.append(passage)
                    else:
                        secondary.append(passage)
                matches = list({passage.id: passage for passage in [*primary, *secondary]}.values())
                for passage in matches[:per_condition]:
                    if len(selected) >= target:
                        break
                    selected.add(passage.id)
        # Cover the requested treatment roles before filling the remaining
        # budget with several paragraphs repeating the same point.
        if eligible and len(selected) < target:
            selected.add(eligible[0][0].id)
        # Regimen, duration and contraindications are part of the answer, even
        # when they repeat neither the condition name nor the query wording.
        # Never prune them merely to satisfy an arbitrary paragraph count.
        if therapy:
            # Reserve the strongest witness for each role. A numeral or a
            # generic caution alone must not reserve unlimited writer slots.
            covered = set()
            for passage, _, roles, _ in rows:
                if regimen_roles:
                    roles = roles | regimen_roles.get(passage.id, set())
                if roles - covered:
                    selected.add(passage.id)
                    covered.update(roles)
        represented = {section_key(row[0]) for row in rows if row[0].id in selected}
        balanced = [row for row in rows if any(relation["kind"] == "subsections" for relation in row[0].relations)]
        for passage, _, _, _ in [*eligible, *balanced]:
            key = section_key(passage)
            if len(selected) < target and key not in represented:
                selected.add(passage.id)
                represented.add(key)
        by_id = {row[0].id: row[0] for row in rows}
        section_counts = {}
        for identifier in selected:
            key = section_key(by_id[identifier])
            section_counts[key] = section_counts.get(key, 0) + 1
        section_cap = maximum if enumerative else 3
        for passage, _, _, _ in eligible:
            if len(selected) >= target:
                break
            if passage.id in selected:
                continue
            key = section_key(passage)
            if section_counts.get(key, 0) >= section_cap:
                continue
            selected.add(passage.id)
            section_counts[key] = section_counts.get(key, 0) + 1
        # A cited paragraph's explicit source link (original table, monograph
        # indication block) is part of the answer, not optional background: keep
        # the linked evidence of the selected paragraphs within a bounded cap.
        linked_cap = (len(rows) if subtree_ids
                      else max(0, settings.AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES))
        if subtree_ids:
            # Winning hierarchical section subtrees are intentionally scoped in
            # full (all nested subsections and paragraphs); do not drop them here.
            for passage, _, _, _ in rows:
                if passage.id in subtree_ids:
                    selected.add(passage.id)
        if linked_cap:
            parents = set(selected)
            linked = 0
            for passage, _, _, _ in rows:
                if linked >= linked_cap:
                    break
                if passage.id in selected or not passage.relations:
                    continue
                if not any(relation["source_id"] in parents for relation in passage.relations):
                    continue
                path = " > ".join(passage.heading_path) or passage.section
                if (passage.media or "drug information" in (passage.title or "").lower()
                        or DOSE_NUMBER.search(passage.text)
                        or re.search(lexical.REGIMEN_HEADING, path, re.I)):
                    selected.add(passage.id)
                    linked += 1
    focused = retain_with_context([row[0] for row in sorted(rows, key=lambda row: row[3])], selected,
                                  protected=subtree_ids or ())
    after_tokens = sum(token_count(passage.text) for passage in focused)
    return focused, {"version": FOCUS_VERSION, "enabled": True, "input_passages": len(passages),
                     "selected_passages": len(focused), "target_passages": target,
                     "enumerative": enumerative,
                     "input_text_tokens": before_tokens, "selected_text_tokens": after_tokens,
                     "duplicate_passages": duplicates, "off_scope_passages": off_scope}
