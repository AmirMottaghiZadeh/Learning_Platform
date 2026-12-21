"""Question-focused original paragraphs, without an additional model request."""
import re
from dataclasses import replace

from django.conf import settings

from apps.ai_lab import lexical
from .chunking import token_count


FOCUS_VERSION = 4
BACKGROUND = re.compile(r"\b(?:epidemiology|etiology|aetiology|pathogenesis|pathophysiology|historical background|definition|diagnosis|diagnostic evaluation)\b", re.I)
NON_DRUG = re.compile(r"\b(?:nonpharmacologic\w*|non[ -]drug|behavioral (?:therapy|treatment|interventions)|psychotherapy|surgical treatment)\b", re.I)
RECOMMENDATION = re.compile(r"\bwe (?:recommend|suggest|prefer|use)\b|\b(?:first[ -]line|initial|preferred) (?:treatment|therapy|medication)|\btreatment of choice\b", re.I)
DOSE_NUMBER = re.compile(r"\d\s*(?:mg|mcg|µg|μg|micrograms?|milligrams?|grams?|g|mL|mEq|IU|units?)\b", re.I)
DURATION = re.compile(r"\bduration\b|\bcontinue (?:therapy|treatment)\b|\bfor (?:\d+|one|two|three|four|six|eight|twelve) (?:days?|weeks?|months?)\b", re.I)
RESTRICTION = re.compile(r"\b(?:avoid|contraindicat\w*|restrict\w*|caution|must not|should not|do not|not recommended|unless|except)\b", re.I)
QUALIFIER = re.compile(RESTRICTION.pattern + r"|\b(?:monitor\w*|maximum|titrate|titration)\b", re.I)
DEPENDENT = re.compile(r"^\s*(?:[-•]\s*)?(?:however\b|unless\b|except\b|only\b|note\b|caution\b|do not\b|avoid\b|this (?:dose|regimen|recommendation|treatment|approach|drug|medication)\b|these (?:doses|patients|recommendations|restrictions)\b|the (?:above|following)\b)", re.I)


def section_key(passage):
    return passage.article_id, passage.target.get("params", {}).get("sectionId"), tuple(passage.heading_path) or (passage.section,)


def _identity(passage):
    return (section_key(passage), passage.content_hash,
            tuple((label.get("quote"), label.get("source_anchor")) for label in passage.context),
            re.sub(r"\s+", " ", passage.text).strip())


def retain_with_context(passages, identifiers):
    """Keep adjacent source qualifications together with their cited evidence.

    Only source ordinals and original short labels may bridge paragraphs;
    neither retrieval rank nor paragraph-ID proximity proves adjacency.
    """
    selected = set(identifiers)
    by_id = {p.id:p for p in passages}
    groups = {}
    for passage in passages:
        if passage.ordinal is not None:
            groups.setdefault(section_key(passage), []).append(passage)
    for group in groups.values():
        group.sort(key=lambda passage: passage.ordinal)
    changed = True
    while changed:
        changed = False
        for identifier in list(selected):
            passage = by_id.get(identifier)
            if passage is not None:
                for relation in passage.relations:
                    parent = relation["source_id"]
                    if parent in by_id and parent not in selected:
                        selected.add(parent)
                        changed = True
        for group in groups.values():
            for left, right in zip(group, group[1:]):
                if left.id not in selected and right.id not in selected:
                    continue
                labels = {label.get("ordinal") for passage in (left, right) for label in passage.context}
                gap = right.ordinal - left.ordinal
                if not 1 <= gap <= 5 or any(ordinal not in labels for ordinal in range(left.ordinal + 1, right.ordinal)):
                    continue
                for candidate in (left, right):
                    if candidate.id not in selected and (DEPENDENT.search(candidate.text) or QUALIFIER.search(candidate.text)):
                        selected.add(candidate.id)
                        changed = True
    # A filtered/missing parent cannot leave a linked dose without its source
    # recommendation/negation. Iterate to cover dependencies of dependencies.
    while True:
        broken = {p.id for p in passages if p.id in selected
                  and p.relations
                  and not any(r["source_id"] in selected for r in p.relations)}
        if not broken:
            break
        selected -= broken
    return [passage for passage in passages if passage.id in selected]


def seed_passages(passages, question, query, *, lookup_kind="topic", audience="general",
                  intent="general", keywords=(), question_profile=None, limit=16):
    """Pick representative paragraphs for source-context link expansion.

    The expansion only needs enough anchors to follow the source's own links;
    it must not pre-prune the evidence the writer will receive. Keep at most a
    few paragraphs from each section, ranked by relevance.
    """
    context = lexical.search_context(question or query, [query], lookup_kind=lookup_kind,
        audience=audience, intent=intent, keywords=keywords, question_profile=question_profile)
    rows = []
    for position, passage in enumerate(passages):
        if passage.media:
            continue
        score = (lexical.heading_score(passage.section, passage.heading_path, context)
                 + lexical.text_score(passage.text, context)
                 + 12 * len(lexical.matching_constraints(
                     " ".join((" > ".join(passage.heading_path) or passage.section, passage.text)), context))
                 + 6 * lexical.therapy_title_fit(passage.title, context))
        rows.append((score, position, passage))
    rows.sort(key=lambda row: (-row[0], row[1]))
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


def focus_passages(passages, question, query, *, lookup_kind="topic", audience="general", intent="general", keywords=(), question_profile=None, regimen_roles=None):
    """Rank relevance, retain required roles and prune whole original paragraphs.

    The passage target is soft: required treatment details and attached source
    qualifications may exceed it.
    No sentence, dose, negation, source label or anchor is rewritten.
    """
    before_tokens = sum(token_count(passage.text) for passage in passages)
    if not settings.AI_LAB_HYBRID_EVIDENCE_FOCUS:
        return passages, {"version": FOCUS_VERSION, "enabled": False, "input_passages": len(passages),
                          "selected_passages": len(passages), "input_text_tokens": before_tokens,
                          "selected_text_tokens": before_tokens, "duplicate_passages": 0, "off_scope_passages": 0}
    context = lexical.search_context(question, [query], lookup_kind=lookup_kind,
        audience=audience, intent=intent, keywords=keywords, question_profile=question_profile)
    if "adverse_effects" in context.intents and re.search(r"\b(?:important|major|serious|significant)\b", query, re.I):
        context = replace(context, aspects=tuple(dict.fromkeys([*context.aspects, "important"])))
    therapy_intents = {"treatment", "drug_therapy", "dose", "renal_dose"}
    therapy = (intent in therapy_intents or context.first_line_regimen
               or bool(question_profile and question_profile.get("regimen_requested"))
               or (intent == "general" and bool(therapy_intents & set(context.intents))))
    specific = set(context.intents) - {"general"}
    enumerative = lexical.enumerative(question, query, question_profile)
    maximum = max(1, min(48, settings.AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES))
    target = maximum if enumerative else min(maximum, 12 if therapy or len(specific) > 1 else 8 if not specific else 6)

    rows, seen, duplicates, off_scope = [], set(), 0, 0
    for position, passage in enumerate(passages):
        identity = _identity(passage)
        if identity in seen:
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
        unwanted_later_line = context.initial_only and lexical.after_initial_therapy(passage.heading_path or (passage.section,))
        if unwanted_later_line:
            off_scope += 1
            continue
        score = (lexical.heading_score(passage.section, passage.heading_path, context)
                 + 2 * lexical.text_score(passage.text, context) + 4 * len(roles)
                 + 4 * lexical.text_score(" ".join(label["quote"] for label in passage.context[-2:]), context)
                 - penalty)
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
        condition_groups = []
        for row in (question_profile or {}).get("conditions", ()) or ():
            if not isinstance(row, dict) or row.get("status") == "excluded":
                continue
            name = row.get("name") if isinstance(row, dict) else row
            words = {word for word in lexical.tokens(str(name or ""))
                     if word not in lexical.STOP_WORDS and word not in {
                         "acute", "chronic", "severe", "mild", "disease", "disorder", "syndrome", "infection"}}
            if words and words not in condition_groups:
                condition_groups.append(words)
        if len(condition_groups) > 1:
            per_condition = 2 if len(condition_groups) <= 3 else 1
            for words in condition_groups:
                matches = []
                for passage, _, _, _ in rows:
                    haystack = set(lexical.tokens(" ".join((
                        passage.title, passage.section, *passage.heading_path, passage.text))))
                    if words & haystack:
                        matches.append(passage)
                        if len(matches) >= per_condition:
                            break
                for passage in matches:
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
        linked_cap = max(0, settings.AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES)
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
    focused = retain_with_context([row[0] for row in sorted(rows, key=lambda row: row[3])], selected)
    after_tokens = sum(token_count(passage.text) for passage in focused)
    return focused, {"version": FOCUS_VERSION, "enabled": True, "input_passages": len(passages),
                     "selected_passages": len(focused), "target_passages": target,
                     "enumerative": enumerative,
                     "input_text_tokens": before_tokens, "selected_text_tokens": after_tokens,
                     "duplicate_passages": duplicates, "off_scope_passages": off_scope}
