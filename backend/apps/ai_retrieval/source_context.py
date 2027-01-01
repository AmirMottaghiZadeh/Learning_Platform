"""Complete selected evidence through source order and literal internal links."""
from dataclasses import replace
from functools import reduce
from hashlib import sha256
import operator
import re
from types import SimpleNamespace

from django.conf import settings
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import F, Q, Window
from django.db.models.functions import Length, RowNumber

from apps.ai_lab import lexical, telemetry
from apps.ai_lab.models import ReferenceArticle, ReferenceParagraph, ReferenceSection
from apps.ai_lab.provider import ProviderError
from apps.ai_lab.section_tree import balanced_paragraphs, expand_sections, therapy_root
from apps.uptodate.search_catalog import normalize
from . import evidence, media, monograph_facts, regimens, source_links
from .chunking import source_metadata
from .models import ReferenceMedia

ROUTE_LABEL = re.compile(r"^(?:oral|intravenous|intramuscular|subcutaneous|topical|intranasal|rectal|parenteral|"
                         r"immediate.release|extended.release|children|adolescents|adults|infants|neonates|"
                         r"initial|maintenance|maximum|note)\b", re.I)
# A monograph's dose line ("Oral: 400 to 600 mg once") is shorter than the
# indexer's 40-character floor, so it carries no retrieval_number. It is still
# the most specific evidence the source holds for an indication, and it is only
# read when a source link leads into that monograph -- never by free-text search.
DOSE_TEXT = re.compile(lexical.DOSE_NUMBER_PATTERN, re.I)
DOSING_HEADING = re.compile(r"dosing|dosage", re.I)
# A catalog root inside a longer clinical phrase is not a drug mention:
# "calcitonin gene-related peptide" is not calcitonin, "dopamine antagonists"
# is not dopamine. Skip a match the next word turns into a class or a pathway.
CLASS_FOLLOW = {"antagonist", "antagonists", "agonist", "agonists", "receptor", "receptors",
                "gene", "genes", "pathway", "pathways", "blocker", "blockers",
                "reuptake", "transporter", "transporters"}


class SourceContext:
    def __init__(self, retriever, query, question, *, audience, intent, concepts, question_profile=None):
        self.regimen_attempts = set()
        self.profile = question_profile
        self.query = query
        self.question = question
        self.r = retriever
        self.audience, self.intent = audience, intent
        self.context = lexical.search_context(question + " " + query, [query], audience=audience, intent=intent,
                                              question_profile=question_profile)
        self.regimen = (intent in {"treatment", "drug_therapy", "dose", "renal_dose"}
                        or lexical.regimen_evidence(question_profile))
        self.drug_intents = [name for name in self.context.intents if name in {
            "treatment", "drug_therapy", "dose", "renal_dose", "adverse_effects", "contraindications",
            "interaction", "pregnancy", "monitoring", "mechanism", "indications"}]
        if self.regimen and "drug_therapy" not in self.drug_intents:
            self.drug_intents.append("drug_therapy")
        if question_profile and self.regimen:
            conditions = [row["name"] for row in question_profile["conditions"] if row["status"] != "excluded"]
            if conditions:
                concepts = [word for word in lexical.tokens(conditions[0]) if word not in lexical.STOP_WORDS]
        noise = {"medical", "medication", "medications", "pharmacotherapy", "regimen", "regimens",
                 "dosing", "dosage", "dose", "doses", "safety", "selection", "restrictions"}
        self.concepts = [word for word in concepts if word not in noise]
        self.medications = set(lexical.tokens(" ".join((question_profile or {}).get("medications", []))))
        population = {"men", "women", "patients", "elderly"}
        condition = [word for word in self.concepts if word not in population]
        if len(condition) >= 2:
            self.concepts = condition
        self.links = getattr(retriever, "_source_link_maps", {})
        retriever._source_link_maps = self.links
        self.result, self.original = {}, set()
        self.section_link_passages = 0
        self.stats = {"neighbors": 0, "subsections": 0, "section_links": 0, "article_links": 0, "graphic_links": 0,
                      "dose_sweep": 0, "denied_links": 0, "unavailable_links": 0, "limited": False}
        # Headroom the dose sweep may use past the passage cap, so link-following
        # cannot crowd out the dose rows a therapy answer needs.
        self.reserve = 0
        self.visited = set()
        self.link_passages = {}
        self.articles = {}

    def sections(self, article):
        cached = self.r._section_cache.get(article.pk)
        if cached is None:
            with telemetry.operation("source_context_query"):
                cached = list(ReferenceSection.objects.filter(article=article).order_by("ordinal"))
            self.r._section_cache[article.pk] = cached
        return cached

    def article(self, identifier):
        self.r.check_cancelled()
        if identifier in self.articles:
            return self.articles[identifier]
        if not self.r.permitted(identifier):
            self.stats["denied_links"] += 1
            self.articles[identifier] = None
            return None
        article = self.r._article_cache.get(identifier)
        if article is None:
            with telemetry.operation("source_context_query"):
                article = ReferenceArticle.objects.filter(generation_id=self.r.generation.source_generation,
                                                          source_id=identifier).first()
            if article is not None:
                self.r._article_cache[identifier] = article
        self.articles[identifier] = article
        return article

    def retrievable(self, row):
        """A numbered paragraph, or a short dose line from a drug monograph.

        The indexer excludes paragraphs under 40 characters, which is exactly
        the length of a monograph's dose line ("Oral: 400 to 600 mg once") and
        of its indication label. Those lines are read only through a source
        link into the monograph, never by free-text search, so they are let
        through here instead of requiring a full index rebuild.
        """
        if row.retrieval_number is not None:
            return True
        # Complex tables and long prose blocks carry original clinical text
        # (e.g. a dose table) but no chunk number. A linked section or a
        # winning subtree already established relevance, so admit them.
        if row.exclusion_reason in {"complex_table", "too_long"}:
            return True
        text = row.text or ""
        if not (DOSE_TEXT.search(text) or lexical.regimen_evidence(self.profile)
                and (regimens.INTERVAL.search(text) or regimens.DURATION.search(text))):
            return False
        if "drug information" not in (row.article.title or "").lower():
            return False
        return bool(DOSING_HEADING.search(" > ".join(row.section.heading_path or [row.section.heading])))

    def passages(self, rows, *, audience=None):
        audience = audience or self.audience
        grouped = {}
        for row in rows:
            if self.retrievable(row):
                actual, _ = source_metadata(row.article.title, row.section.heading_path or [row.section.heading])
                if ((audience == "pediatric" and actual == "adult")
                        or (audience == "adult" and actual == "pediatric")):
                    continue
                grouped.setdefault(row.article_id, []).append(row)
        chunks = [SimpleNamespace(source_id=items[0].article.source_id,
                  content_hash=items[0].article.content_hash, block_ids=[row.pk for row in items])
                  for items in grouped.values()]
        with telemetry.operation("source_context_passages"):
            return self.r.passages(chunks, consume=False,
                prefetched=[row for items in grouped.values() for row in items], allow_unretrievable=True)

    def add(self, passage, parent, kind, label=""):
        if passage.id == parent.id or (passage.id in self.original and kind != "dose_sweep"):
            return False
        pending, seen = [parent.id], set()
        while pending:
            identifier = pending.pop()
            if identifier == passage.id:
                return False
            if identifier not in seen:
                seen.add(identifier)
                ancestor = self.result.get(identifier)
                if ancestor is not None:
                    pending.extend(row["source_id"] for row in ancestor.relations)
        relation = {"source_id": parent.id, "kind": kind, "label": label[:240]}
        if passage.id in self.result:
            old = self.result[passage.id]
            if relation not in old.relations:
                self.result[passage.id] = replace(old, relations=(*old.relations, relation))
            return False
        if len(self.result) >= max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
            self.stats["limited"] = True
            return False
        self.result[passage.id] = replace(passage, relations=(*passage.relations, relation))
        self.stats[kind] += 1
        return True

    def neighbors(self, seed):
        if seed.ordinal is None or seed.media:
            return
        if len(self.result) >= max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
            self.stats["limited"] = True
            return
        section = seed.target.get("params", {}).get("sectionId")
        rows = ReferenceParagraph.objects.filter(article__generation_id=self.r.generation.source_generation,
            article__source_id=seed.article_id, section__source_id=section,
            ordinal__gte=max(0, seed.ordinal-1),
            ordinal__lte=seed.ordinal+max(1, settings.AI_LAB_SOURCE_CONTEXT_NEIGHBORS)).select_related("article", "section").order_by("ordinal")
        article = self.article(seed.article_id)
        if article is not None and "drug information" in article.title.lower():
            original = next((row for row in rows if row.ordinal == seed.ordinal), None)
            if original is not None:
                base = ReferenceParagraph.objects.filter(article=article, section_id=original.section_id)
                rows = self.indication_rows(base, [original])
        self.add_group(self.passages(rows), seed, "neighbors")

    def neighbors_many(self, seeds):
        """Read neighbour windows once per source section instead of once per seed."""
        plain, drug_info = [], []
        for seed in seeds:
            if seed.media or seed.ordinal is None:
                continue
            article = self.article(seed.article_id)
            if article is not None and "drug information" in article.title.lower():
                drug_info.append(seed)
            else:
                plain.append(seed)
        window = max(1, settings.AI_LAB_SOURCE_CONTEXT_NEIGHBORS)
        groups = {}
        for seed in plain:
            section = seed.target.get("params", {}).get("sectionId")
            groups.setdefault((seed.article_id, section), []).append(seed)
        for (article_id, section_id), group in groups.items():
            if len(self.result) >= max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
                self.stats["limited"] = True
                break
            condition = reduce(operator.or_, [
                Q(ordinal__gte=max(0, seed.ordinal - 1), ordinal__lte=seed.ordinal + window)
                for seed in group])
            rows = list(ReferenceParagraph.objects.filter(
                article__generation_id=self.r.generation.source_generation,
                article__source_id=article_id, section__source_id=section_id,
            ).filter(condition).select_related("article", "section").order_by("ordinal"))
            for seed in group:
                subset = [row for row in rows
                          if max(0, seed.ordinal - 1) <= row.ordinal <= seed.ordinal + window]
                self.add_group(self.passages(subset), seed, "neighbors")
        for seed in drug_info:
            self.neighbors(seed)

    def add_group(self, passages, parent, kind, label=""):
        additions = {p.id for p in passages if p.id not in self.result}
        if len(self.result) + len(additions) > max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
            self.stats["limited"] = True
            return
        for passage in passages:
            self.add(passage, parent, kind, label)

    def indication_rows(self, base, matches):
        candidates = self.indication_neighbors(base, matches)
        return self.select_indication_rows(matches, candidates)

    def indication_neighbors(self, base, matches):
        distance = max(3, settings.AI_LAB_SOURCE_CONTEXT_NEIGHBORS)
        condition = reduce(operator.or_, [Q(section_id=row.section_id,
            ordinal__gte=max(0, row.ordinal-1), ordinal__lte=row.ordinal+distance) for row in matches])
        return {(row.section_id,row.ordinal):row for row in base.filter(condition)
                      .select_related("article", "section")}

    def select_indication_rows(self, matches, candidates):
        distance = max(3, settings.AI_LAB_SOURCE_CONTEXT_NEIGHBORS)
        matched = {row.pk for row in matches}
        selected = {}
        for seed in matches:
            preceding = candidates.get((seed.section_id,seed.ordinal-1))
            if preceding is not None and re.search(r"^\s*(?:note|however|caution|avoid|do not)\b", preceding.text, re.I):
                selected[preceding.pk] = preceding
            for ordinal in range(seed.ordinal, seed.ordinal+distance+1):
                row = candidates.get((seed.section_id,ordinal))
                if row is None:
                    break
                if row.pk not in matched and row.text.endswith(":") and not ROUTE_LABEL.search(row.text):
                    break
                if self.retrievable(row):
                    selected[row.pk] = row
        return sorted(selected.values(), key=lambda row:row.ordinal)[:24]

    def source_indication_labels(self, base, parent):
        """Match original indication labels to the linking source's own words.

        A subtype need not be repeated in a monograph (e.g. the source says
        seizure types, while the dosing label says seizures). No medical
        synonym/indication is invented here; the writer still sees both the
        source relationship and the original label and must verify applicability.
        """
        generic = {"drug", "drugs", "dose", "doses", "dosing", "dosage", "therapy", "treatment",
            "initial", "maintenance", "monotherapy", "adjunctive", "oral", "intravenous", "note",
            "adult", "adults", "children", "infants", "patients", "patient", "daily", "guidance",
            "type", "types", "first", "line", "most", "best", "general", "efficacy", "established",
            "evidence", "data", "available", "limited", "clinical", "study", "studies", "results",
            "variable", "optimal", "effective", "effectiveness", "formulation", "preparation"}
        def words(text):
            return {word.rstrip("s") for word in lexical.tokens(text)
                    if word not in lexical.STOP_WORDS and word not in generic and len(word)>3}
        # Reference titles and evidence-quality wording do not identify an
        # indication ("efficacy not established" must not outrank "seizures").
        source_words = words(re.sub(r"\(See\b[^)]*\)","",parent.text,flags=re.I))
        condition_words = words(" ".join(self.concepts))
        labels = list(base.filter(text__endswith=":").annotate(size=Length("text"))
            .filter(size__lte=180).select_related("article","section").order_by("ordinal"))
        scored = [(4*len(words(row.text) & condition_words)+len(words(row.text) & source_words), row) for row in labels]
        best = max((score for score,_ in scored), default=0)
        return [row for score,row in scored if score == best][:2] if best else []

    def section_rows(self, article, identifier):
        sections = self.sections(article)
        # Some snapshots repeat an anchor in an empty outline node and the
        # actual body. Resolve all occurrences in this same article, rather
        # than silently choosing the empty outline and missing its regimen.
        roots = {row.pk for row in sections if row.source_id == identifier}
        return self.branch_rows(article, sections, roots) if roots else []

    def linked_section_rows(self, article, identifier):
        """Bounded paragraphs of a linked section, ranked by current aspect.

        A source link proves the target section is related, not that every
        paragraph in a long section belongs in the writer's evidence. Keep the
        most relevant paragraphs in their original source order.
        """
        rows = list(self.section_rows(article, identifier))
        cap = max(1, settings.AI_LAB_SOURCE_CONTEXT_LINKED_SECTION_PASSAGES)
        if len(rows) <= cap:
            return rows

        def relevance(row):
            section = row.section
            return (lexical.heading_score(section.heading, section.heading_path, self.context)
                    + lexical.text_score(row.text, self.context))

        keep = sorted(rows, key=lambda row: (-relevance(row), row.ordinal))[:cap]
        return sorted(keep, key=lambda row: row.ordinal)

    def branch_rows(self, article, sections, roots):
        allowed = expand_sections(sections, roots)
        rows = ReferenceParagraph.objects.filter(article=article, section_id__in=allowed)
        if "drug information" in (article.title or "").lower():
            # Keep the short dose lines and indication labels of dosing
            # branches; elsewhere in the article they are only labels.
            dosing = {section.pk for section in sections if DOSING_HEADING.search(section.heading or "")}
            short = set(expand_sections(sections, dosing)) & set(allowed)
            rows = rows.filter(
                Q(retrieval_number__isnull=False)
                | Q(exclusion_reason__in=["complex_table", "too_long"])
                | Q(section_id__in=short, exclusion_reason="too_short"))
        else:
            rows = rows.filter(
                Q(retrieval_number__isnull=False)
                | Q(exclusion_reason__in=["complex_table", "too_long"]))
        return balanced_paragraphs(rows.select_related("article", "section"), 24)

    def therapy_subsections(self, seeds):
        if not self.regimen:
            return
        budget = max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES // 2)
        ceiling = max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve
        visited = set()
        for seed in seeds:
            if self.stats["subsections"] >= budget or len(self.result) >= ceiling:
                if len(self.result) >= ceiling:
                    self.stats["limited"] = True
                return
            article = self.article(seed.article_id)
            # Monographs can repeat a dose family across indications. Their
            # separate indication-aware lookup must retain its tighter scope.
            if article is None or "drug information" in article.title.lower():
                continue
            sections = self.sections(article)
            by_id = {section.pk: section for section in sections}
            anchor = seed.target.get("params", {}).get("sectionId")
            matches = [section for section in sections if section.source_id == anchor and section.hierarchy_known]
            for section in matches:
                root = therapy_root(section, by_id)
                if root is None or root.pk in visited:
                    continue
                visited.add(root.pk)
                rows = self.branch_rows(article, sections, {root.pk})
                for passage in self.passages(rows):
                    if self.stats["subsections"] >= budget:
                        self.stats["limited"] = True
                        return
                    self.add(passage, seed, "subsections", root.heading)

    def monograph_dose_rows(self, monograph, parent, *, audience=None, limit=None, label=""):
        """Return the original rows of the monograph indication block matching the citing source."""
        limit = limit or max(1, settings.AI_LAB_DRUG_FACT_MAX_ROWS_PER_DRUG)
        effective = audience or self.audience
        if effective == "general" and parent is not None:
            inherited, _ = source_metadata(parent.title, parent.heading_path or [parent.section])
            if inherited in {"adult", "pediatric"}:
                effective = inherited
        allowed = []
        for section in self.sections(monograph):
            path = section.heading_path or [section.heading]
            if not monograph_facts.DOSE_SECTION.search(" > ".join(path)):
                continue
            actual, _ = source_metadata(monograph.title, path)
            if actual != "general" and effective in {"adult", "pediatric"} and actual != effective:
                continue
            allowed.append(section.pk)
        if not allowed:
            return []
        rows = list(ReferenceParagraph.objects.filter(article=monograph, section_id__in=allowed)
            .filter(Q(retrieval_number__isnull=False) | Q(exclusion_reason="too_short")
                    | Q(exclusion_reason__in=["complex_table", "too_long"]))
            .select_related("article", "section").order_by("section__ordinal", "ordinal")[:400])
        profile = self.profile or {}
        conditions = profile.get("conditions", ()) or ()
        context = [self.query or "", " ".join(self.concepts),
            str(profile.get("focus") or ""), str(profile.get("care_setting") or ""),
            " ".join(str(value) for value in profile.get("constraints", ()) or ()),
            " ".join(row.get("name", "") if isinstance(row, dict) else str(row) for row in conditions)]
        if parent is not None:
            parent_text = parent.text or ""
            mention = ""
            if label:
                aliases = sorted(regimens.drug_aliases(label), key=len, reverse=True)
                alias_pattern = "|".join(r"[^a-z0-9]+".join(re.escape(word) for word in alias.split()) for alias in aliases if alias)
                match = re.search(r"\b(?:" + alias_pattern + r")\b", parent_text, re.I) if alias_pattern else None
                if match:
                    left = max(parent_text.rfind(mark, 0, match.start()) for mark in ".!?\n")
                    ends = [pos for pos in (parent_text.find(mark, match.end()) for mark in ".!?\n") if pos >= 0]
                    right = min(ends) if ends else len(parent_text)
                    mention = parent_text[left + 1:right + 1]
            if not mention:
                mention = parent_text[:300]
            context.extend([parent.title, parent.section, " > ".join(parent.heading_path), mention])
        chosen, meta = monograph_facts.select_rows(rows, context=" ".join(context),
            title=parent.title if parent is not None else monograph.title, limit=limit)
        if chosen:
            self.stats["monograph_blocks"] = self.stats.get("monograph_blocks", 0) + 1
        return chosen

    def linked_article(self, article, parent, link, *, depth=0, kind="article_links"):
        if len(self.result) >= max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
            self.stats["limited"] = True
            return
        if (getattr(self.r.scope, "pinned", False)
                and article.source_id not in set(self.r.scope.ids)):
            # Article-scoped search is pinned to the reader's topic set.
            return
        audience = self.audience
        if audience == "general":
            inherited, _ = source_metadata(parent.title, parent.heading_path or [parent.section])
            if inherited in {"adult", "pediatric"}:
                audience = inherited
        if article.is_directory:
            if depth >= 1:
                return
            for child in article.related_topics[:3]:
                identifier = str(child.get("id", ""))
                if not source_links.IDENTIFIER.fullmatch(identifier):
                    continue
                if not self.r.register_related(article.source_id, identifier, kind="directory_link"):
                    continue
                target = self.article(identifier)
                if target is not None:
                    self.linked_article(target, parent, link, depth=depth+1)
            return
        drug = "drug information" in article.title.lower()
        if drug and not self.drug_intents:
            return
        if (not drug and settings.AI_LAB_TAG_SCOPED_SEARCH
                and getattr(self.r.scope, "established", False)
                and getattr(self.r.scope, "roots", None)
                and article.source_id not in set(self.r.scope.roots)):
            # Tag-scoped retrieval expands only its bound topic roots; drug
            # monographs stay allowed because they carry the requested dosing.
            return
        identifier = link.get("section_id", "")
        if identifier:
            rows = self.linked_section_rows(article, identifier)
        else:
            if drug and self.regimen:
                rows = self.monograph_dose_rows(article, parent, audience=audience, label=link.get("label", ""))
                if rows:
                    self.add_group(self.passages(rows, audience=audience), parent, kind, link["label"])
                return
            sections = self.sections(article)
            pattern = (lexical.REGIMEN_HEADING if drug and self.regimen
                       else "|".join(lexical.INTENTS[name][1] for name in self.drug_intents) if drug
                       else lexical.INTENTS[self.intent][1])
            selected = [s for s in sections if re.search(pattern, " > ".join(s.heading_path) or s.heading, re.I)]
            def correct_population(section):
                actual, _ = source_metadata(article.title, section.heading_path or [section.heading])
                return not ((audience == "pediatric" and actual == "adult")
                            or (audience == "adult" and actual == "pediatric"))
            selected = [s for s in selected if correct_population(s)]
            selected.sort(key=lambda s: -lexical.heading_score(s.heading, s.heading_path, self.context))
            base = ReferenceParagraph.objects.filter(article=article, section__in=selected[:8])
            matches = []
            if self.concepts:
                expression = reduce(operator.and_, [SearchQuery(word, config="english") for word in self.concepts])
                matches = list(base.annotate(document=SearchVector("text", config="english"))
                    .filter(document=expression).select_related("article", "section").order_by("ordinal")[:8])
            if drug and self.regimen and not matches and link.get("drug"):
                matches = self.source_indication_labels(base,parent)
            if drug and self.regimen and not matches:
                # A link proves a mention, not an indication or recommendation.
                # Do not borrow another condition's dose when the indication is absent.
                return
            if matches:
                rows = self.indication_rows(base, matches)
            else:
                rows = balanced_paragraphs(base.filter(
                    Q(retrieval_number__isnull=False)
                    | Q(exclusion_reason__in=["complex_table", "too_long"]))
                    .select_related("article", "section"), 16)
        self.add_group(self.passages(rows,audience=audience), parent, kind, link["label"])

    def follow(self, parent, link, counts):
        if len(self.result) >= max(1, settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES) + self.reserve:
            self.stats["limited"] = True
            return
        kind = link["kind"]
        identifier = link.get("target_id", parent.article_id)
        if kind == "article" and identifier == parent.article_id and link.get("section_id"):
            kind = "section"
        identity = (kind, identifier, link.get("section_id", ""))
        if identity in self.visited:
            # The same original target can be linked from several cited
            # paragraphs (e.g. a drug named in two recommendations). Keep every
            # citing paragraph as a relation so focus can retain it when any of
            # those paragraphs is selected.
            relation = {"source_id": parent.id, "kind": kind, "label": link.get("label", "")[:240]}
            for passage_id in self.link_passages.get(identity, ()):
                old = self.result.get(passage_id)
                if old is not None and relation not in old.relations:
                    self.result[passage_id] = replace(old, relations=(*old.relations, relation))
            return
        if kind == "article" and identifier != parent.article_id \
                and counts["article"] >= settings.AI_LAB_SOURCE_CONTEXT_LINKED_ARTICLES:
            self.stats["limited"] = True
            return
        self.visited.add(identity)
        new_related = (settings.AI_LAB_TAG_SCOPED_SEARCH and identifier not in self.r.scope.ids)
        if (kind == "article" and identifier != parent.article_id
                and settings.AI_LAB_TAG_SCOPED_SEARCH
                and getattr(self.r.scope, "established", False)
                and getattr(self.r.scope, "roots", None)
                and identifier not in set(self.r.scope.roots)):
            target_article = self.article(identifier)
            if target_article is not None and "drug information" not in target_article.title.lower():
                return
        if kind != "graphic" and identifier != parent.article_id:
            if not self.r.register_related(parent.article_id, identifier):
                self.stats["limited"] = True
                return
        if kind == "graphic":
            if counts[kind] >= 4:
                self.stats["limited"] = True
                return
            counts[kind] += 1
            prefix = "graphic-" + identifier + "-"
            rows = ReferenceMedia.objects.filter(generation=self.r.generation, source_id=parent.article_id,
                content_hash=parent.content_hash, media_key__startswith=prefix).order_by("pk")[:2]
            added = []
            for row in rows:
                raw = source_links.services.get_topic(identifier, include_memberships=False)
                if raw is None or sha256(raw["body_html"].encode()).hexdigest() != row.descriptor.get("graphic_hash"):
                    raise ProviderError("REFERENCE_INDEX_STALE")
                row_passage = media.passage(row)
                if row_passage is not None:
                    self.add(row_passage, parent, "graphic_links", link["label"])
                    if row_passage.id in self.result:
                        added.append(row_passage.id)
            self.link_passages[identity] = added
            return
        if kind == "section" or identifier == parent.article_id:
            if counts["section"] >= 4:
                self.stats["limited"] = True
                return
            article = self.article(parent.article_id)
            remaining = max(0, settings.AI_LAB_SOURCE_CONTEXT_SECTION_PASSAGES - self.section_link_passages)
            if article is not None and remaining:
                before = len(self.result)
                before_ids = set(self.result)
                candidates = [passage for passage in self.passages(
                    self.linked_section_rows(article, link.get("section_id", "")))
                    if passage.id not in self.result]
                self.add_group(candidates[:remaining], parent, "section_links", link["label"])
                added = len(self.result) - before
                self.link_passages[identity] = [passage_id for passage_id in self.result if passage_id not in before_ids]
                self.section_link_passages += added
                counts["section"] += int(added > 0)
            else:
                self.stats["limited"] = True
            return
        article = self.article(identifier)
        before = len(self.result)
        before_ids = set(self.result)
        if article is not None:
            self.linked_article(article, parent, link)
            self.link_passages[identity] = [passage_id for passage_id in self.result if passage_id not in before_ids]
            counts["article"] += int(len(self.result) > before)
        else:
            self.stats["unavailable_links"] += 1
        if len(self.result) == before:
            self.visited.discard(identity)
        if new_related and not any(p.article_id == identifier for p in self.result.values()) \
                and not any(row["parent"] == identifier for row in self.r.scope.related.values()):
            self.r.scope.related.pop(identifier,None)

    def complete_regimens(self, catalog, limit):
        parents, priorities = {}, {}
        indications = [normalize(c["name"]) for c in self.profile["conditions"] if c["status"] != "excluded"]
        population = lexical.context_words(" ".join((self.query, *self.profile["constraints"]))) & {"pregnancy", "nonpregnant"}
        requested = regimens.requested_population(
            " ".join((self.query, *self.profile["constraints"], *indications)), self.audience)
        try:
            root_order = {str(aid): n for n, aid in enumerate(list(self.r.scope.ids))}
        except Exception:
            root_order = {}
        requested_later = regimens.later_line_requested(" ".join([
            self.question or "", self.query or "", str(self.profile.get("focus", "")),
            *indications,
        ]))
        for passage in self.result.values():
            if passage.media or "drug information" in passage.title.lower():
                continue
            path = " > ".join(passage.heading_path) or passage.section
            scoped = lexical.context_words(" ".join((passage.title, *passage.heading_path, passage.text)))
            for name, sentence in regimens.treatment_drug_sentences(passage, catalog, CLASS_FOLLOW):
                # A dose written for older adults or renal impairment is not the
                # routine adult regimen of a general question and must not become
                # the citation parent for that drug's dose sweep.
                if regimens.unrequested_population(path, sentence, requested):
                    continue
                # Recommendation stays attached to the sentence that names the
                # drug: "SSRIs (such as escitalopram or sertraline) are
                # first-line options" outranks a neighbouring "other options
                # include ..." list that shares the same paragraph.
                priority = (
                    population == {"pregnancy"} and regimens.uses_adult_regimen(passage, " ".join(name), indications),
                    bool(population and population <= scoped),
                    *regimens.drug_priority(requested_later, passage, sentence, root_order=root_order)[1:],
                )
                if name not in parents or priority > priorities[name]:
                    parents[name], priorities[name] = passage, priority

        names = [" ".join(name) for name in sorted(parents, key=priorities.get, reverse=True)]
        explicit = self.profile.get("medications", ()) if self.profile["kind"] == "drug_question" else ()
        if explicit:
            wanted = {normalize(name) for name in explicit}
            parents = {name: parent for name, parent in parents.items() if " ".join(name) in wanted}
            names = sorted(wanted)
        self.stats["regimen_drugs"] = names
        covered = regimens.regimen_roles(self.result.values(), names, self.profile, self.query, self.audience)
        parts = set().union(*covered.values())
        # Each sweep has its own allowance.  Previously attempted monographs are
        # still never reopened, but the first sweep's list ("other options
        # include ...") cannot starve the drugs that follow links later in the
        # same expansion.
        remaining = limit
        if remaining <= 0:
            return
        candidates = {}
        for name in sorted(parents, key=priorities.get, reverse=True):
            parent = parents[name]
            if all((" ".join(name), part) in parts for part in regimens.PARTS):
                continue
            editions = catalog[name]
            pediatric = self.audience == "pediatric"
            identifier, _ = min(editions, key=lambda row: (
                ("pediatric" in row[1].lower()) != pediatric,
                not row[1].lower().endswith(": drug information"), row[0]))
            if identifier in self.regimen_attempts or not self.r.permitted(identifier):
                continue
            candidates[identifier] = parent
            if len(candidates) >= remaining:
                break
        if not candidates:
            return

        # One bounded read per stage for all missing drugs. The monograph's
        # indication blocks are matched to the citing paragraph, article and
        # question instead of requiring the exact condition words to appear in
        # a dosing paragraph.
        self.regimen_attempts.update(candidates)
        self.r.check_cancelled()
        # Batch immutable metadata for all candidate monographs: one article
        # query and one section query instead of a round-trip per drug.
        missing_ids = [identifier for identifier in candidates
                       if identifier not in self.r._article_cache]
        if missing_ids:
            with telemetry.operation("source_context_query"):
                for article in ReferenceArticle.objects.filter(
                        generation_id=self.r.generation.source_generation,
                        source_id__in=missing_ids):
                    self.r._article_cache[article.source_id] = article
        candidate_articles = []
        for identifier, parent in candidates.items():
            monograph = self.article(identifier)
            if monograph is not None:
                candidate_articles.append((identifier, parent, monograph))
        missing_pks = [monograph.pk for _, _, monograph in candidate_articles
                       if monograph.pk not in self.r._section_cache]
        if missing_pks:
            grouped = {}
            with telemetry.operation("source_context_query"):
                for section in ReferenceSection.objects.filter(
                        article_id__in=missing_pks).order_by("article_id", "ordinal"):
                    grouped.setdefault(section.article_id, []).append(section)
            for article_pk, sections in grouped.items():
                self.r._section_cache[article_pk] = sections
        rows = []
        for identifier, parent, monograph in candidate_articles:
            rows.extend(self.monograph_dose_rows(monograph, parent, audience=self.audience))
        if not rows:
            return
        passages = self.passages(rows)
        roles = regimens.regimen_roles(passages, names, self.profile, self.query, self.audience,
                                      source_parents=candidates)
        self.reserve = limit * 6
        for identifier, parent in candidates.items():
            group = [p for p in passages if p.article_id == identifier]
            useful = [p.id for p in group if roles.get(p.id, set()) - parts]
            if not useful:
                continue
            retained = evidence.retain_with_context(group, useful)
            if retained and self.r.register_related(parent.article_id, identifier, kind="source_mention"):
                self.add_group(retained, parent, "dose_sweep", retained[0].title.split(":", 1)[0])
        self.reserve = 0

    def sweep_drug_doses(self):
        """Open the monographs of drugs the evidence itself names.

        A topic can name a drug without linking it, or its link can lose the
        budget to a comparator. The monograph is where the dose for the asked
        indication lives, so those drugs are opened directly, after the link
        path, through the same indication-aware path as a followed link.
        Bounded by AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS; no model call is made.
        """
        if not self.regimen:
            return
        from .retrieval import drug_name_catalog
        names = drug_name_catalog(self.r.generation.source_generation)
        present = {p.article_id for p in self.result.values()}
        added = 0
        limit = max(0, settings.AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS)
        if self.profile and lexical.regimen_evidence(self.profile) and self.concepts and limit:
            with telemetry.operation("source_context_regimens"):
                self.complete_regimens(names, limit)
            return
        self.reserve = limit * 6

        def preferred(entries):
            adult = [row for row in entries if row[1].lower().endswith(": drug information")]
            pediatric = [row for row in entries if "pediatric" in row[1].lower()]
            return (pediatric or adult or entries) if self.audience == "pediatric" else (adult or entries)

        # Count mentions across the whole evidence first: a drug the answer will
        # discuss appears in several selected paragraphs, while an incidental
        # name (an interacting drug in a warning) appears once.
        counts, parents, order = {}, {}, {}
        for passage in list(self.result.values()):
            if passage.media:
                continue
            parent = self.article(passage.article_id)
            if parent is None or "drug information" in parent.title.lower():
                continue
            path = " > ".join(passage.heading_path) or passage.section
            if re.search(r"to avoid|contraindicat", path, re.I):
                continue
            words = normalize(passage.text).split()[:400]
            found = set()
            for position in range(len(words)):
                for size in range(min(6, len(words) - position), 0, -1):
                    name = tuple(words[position:position + size])
                    if name in names and (position + size >= len(words)
                                          or words[position + size] not in CLASS_FOLLOW):
                        found.add(name)
            for name in found:
                counts[name] = counts.get(name, 0) + 1
                order.setdefault(name, len(order))
                parents.setdefault(name, passage)

        per_section = {}
        for name in sorted(counts, key=lambda key: (-counts[key], order[key])):
            if added >= limit:
                break
            section = parents[name].section
            # Three monographs per source section: one section (triptans) would
            # otherwise take the whole budget and leave the NSAID branch bare.
            if per_section.get(section, 0) >= 3:
                continue
            options = [identifier for identifier, _ in preferred(names[name])]
            if not options or options[0] in present:
                continue
            identifier = options[0]
            passage = parents[name]
            monograph = self.article(identifier)
            if monograph is None or not self.r.register_related(passage.article_id, identifier,
                                                                kind="source_mention"):
                continue
            present.add(identifier)
            self.linked_article(monograph, passage, {"kind": "article", "target_id": identifier,
                "section_id": "", "drug": True, "label": " ".join(name)}, kind="dose_sweep")
            added += 1
            per_section[section] = per_section.get(section, 0) + 1
        self.reserve = 0

    def expand(self, seeds):
        self.result = {p.id:p for p in seeds}
        self.original = set(self.result)
        leading = list(dict.fromkeys(p.article_id for p in seeds if not p.media))[
            :max(1, settings.AI_LAB_SOURCE_CONTEXT_START_ARTICLES,
                 settings.AI_LAB_SOURCE_CONTEXT_LEAD_ARTICLES)]
        with telemetry.operation("source_context_seeds"):
            # A drug monograph reached directly (not among the leading articles)
            # still needs the dose rows that sit below its indication label. Without
            # them the answer sees the label only and reports "no dose evidence"
            # while the dose is in the next source paragraph. Bounded by the same
            # linked-article budget so one question cannot pull every monograph.
            neighbor_articles = set(leading)
            extra_articles = max(0, settings.AI_LAB_SOURCE_CONTEXT_LINKED_ARTICLES)
            neighbor_seeds = []
            for seed in seeds:
                if seed.media:
                    continue
                if seed.article_id in neighbor_articles:
                    neighbor_seeds.append(seed)
                    continue
                if not self.regimen or extra_articles <= 0:
                    continue
                article = self.article(seed.article_id)
                if article is None or "drug information" not in article.title.lower():
                    continue
                neighbor_articles.add(seed.article_id)
                extra_articles -= 1
                neighbor_seeds.append(seed)
            self.neighbors_many(neighbor_seeds)
        # Resolve local section references first. Their paragraphs can contain
        # the actual drug links (summary -> selection/dosing -> monograph).
        # Only then follow one outward hop; never crawl linked article bodies.
        counts = {"section":0, "article":0, "graphic":0}
        scanned, related_scanned, pending = set(), set(), []

        def avoided_mention(text, label):
            if not label:
                return False
            lowered, target = (text or "").lower(), label.lower()
            index = lowered.find(target)
            while index >= 0:
                left = max(lowered.rfind(mark, 0, index) for mark in ".!?\n")
                ends = [pos for pos in (lowered.find(mark, index + len(target)) for mark in ".!?\n") if pos >= 0]
                right = min(ends) if ends else len(lowered)
                if re.search(r"\b(?:avoid(?:ed)?|contraindicat\w*|not recommended|do not use|should not be used)\b",
                             lowered[left + 1:right + 1]):
                    return True
                index = lowered.find(target, index + len(target))
            return False
        with telemetry.operation("source_context_scan"):
            while True:
                parents = [p for p in self.result.values() if p.article_id in leading
                           and not p.media and p.id not in scanned]
                if not parents:
                    break
                local = []
                for parent in parents:
                    scanned.add(parent.id)
                    article = self.article(parent.article_id)
                    if article is None:
                        continue
                    if parent.article_id not in self.links:
                        with telemetry.operation("source_links"):
                            self.links[parent.article_id] = source_links.load(article)
                    if parent.article_id not in related_scanned:
                        related_scanned.add(parent.article_id)
                        terms = set(self.concepts) | self.medications
                        for link in self.links[parent.article_id].get(source_links.RELATED, []):
                            shared = terms.intersection(lexical.tokens(link["label"]))
                            if shared:
                                pending.append((4,-len(shared),len(pending),parent,link))
                    anchor = parent.target.get("params", {}).get("searchAnchor")
                    for link in self.links[parent.article_id].get(anchor, []):
                        if self.regimen and link.get("drug") and re.search(
                                r"\b(?:to avoid|contraindicat\w*)\b", " > ".join(parent.heading_path) or parent.section,re.I):
                            continue
                        if self.regimen and link.get("drug") and avoided_mention(parent.text, link.get("label", "")):
                            continue
                        score = lexical.heading_score(parent.section, parent.heading_path, self.context)
                        same_article = link.get("target_id",parent.article_id) == parent.article_id
                        if link["kind"] == "section" or (same_article and link.get("section_id")):
                            label_score = lexical.heading_score(link["label"],[link["label"]],self.context)
                            if self.regimen and re.search(
                                    r"dosing|dosage|selection|regimen|medical|medication|pharmacolog",link["label"],re.I):
                                label_score += 8
                            local.append((-label_score,-score,len(local),parent,link))
                        elif not same_article or link["kind"] == "graphic":
                            priority = 1 if link["kind"] == "graphic" else 3
                            pending.append((priority,-score,len(pending),parent,link))
                before = set(self.result)
                for _, _, _, parent, link in sorted(local,key=lambda row:row[:3]):
                    self.follow(parent,link,counts)
                if not (set(self.result)-before):
                    break
        targets = {row[4].get("target_id") for row in pending if row[4]["kind"] == "article"}
        with telemetry.operation("source_context_targets"):
            drug_ids = set(ReferenceArticle.objects.filter(generation_id=self.r.generation.source_generation,
                source_id__in=targets, title__icontains="drug information").values_list("source_id", flat=True))
        if self.regimen:
            def drug_priority(priority, parent, link):
                if link["kind"] == "graphic":
                    return 0
                if link.get("target_id") not in drug_ids:
                    return priority+2
                label = set(lexical.tokens(link["label"]))
                heading = set(lexical.tokens(parent.section))
                direct = bool(label) and label == heading
                # The source's dedicated medication/recommendation section
                # outranks its incidental mentions or comparator paragraphs.
                recommended = bool(evidence.RECOMMENDATION.search(parent.text))
                if direct and recommended:
                    return 0
                if recommended:
                    return 1
                return 2 if direct else 3
            pending = [(drug_priority(priority,parent,link), score, order, parent, link)
                       for priority, score, order, parent, link in pending]
        # Cover distinct source sections/families before spending every slot
        # on interchangeable options listed in one paragraph.
        balanced, depths, seen_targets = [], {}, {}
        for priority, score, order, parent, link in sorted(pending,key=lambda row:row[:3]):
            identity = (link["kind"],link.get("target_id"),link.get("section_id", ""))
            if seen_targets.get(identity,0) >= 2:
                continue
            seen_targets[identity] = seen_targets.get(identity,0)+1
            group = (parent.article_id, parent.target.get("params",{}).get("sectionId"), priority)
            depth = depths.get(group,0)
            depths[group] = depth+1
            balanced.append((priority,depth,score,order,parent,link))
        # Reserve scoped article slots for missing treatment regimens before
        # incidental outgoing links can exhaust the shared allowance.
        targeted = self.profile and lexical.regimen_evidence(self.profile) and self.concepts
        if targeted:
            with telemetry.operation("source_context_sweep"):
                self.sweep_drug_doses()
        topic_ids = {p.id for p in self.result.values() if "drug information" not in p.title.lower()}
        with telemetry.operation("source_context_follow"):
            for _, _, _, _, parent, link in sorted(balanced, key=lambda row:row[:4]):
                self.follow(parent, link, counts)
        # The linked sections name drugs the seeds never mentioned (a NSAID
        # list inside the treatment topic). Sweep again over the whole set.
        if not targeted or any(p.id not in topic_ids and "drug information" not in p.title.lower()
                               for p in self.result.values()):
            with telemetry.operation("source_context_sweep"):
                self.sweep_drug_doses()
        # Broad treatment subsections come last: an explicit source link
        # (e.g. a paragraph pointing to another article's blood-pressure
        # section) and the dose sweep must not be crowded out by a generic
        # section grab that fills the passage cap first.
        with telemetry.operation("source_context_seeds"):
            self.therapy_subsections([seed for seed in seeds if seed.article_id in leading and not seed.media])
        return list(self.result.values()), self.stats


def enrich_selected(retriever, passages, question, query, *, audience, intent, concepts, question_profile=None):
    """Follow explicit source links/tables of the finally selected paragraphs.

    The first expansion works around the initial seeds; a later paragraph that
    reaches the answer through focus or section expansion can still point to an
    original table, monograph block or related section that was never followed.
    This bounded pass adds only targets not already present in the evidence.
    """
    if not settings.AI_LAB_SOURCE_CONTEXT_ENABLED or not passages:
        return passages, {"enabled": False}
    limit = max(0, settings.AI_LAB_SOURCE_CONTEXT_SELECTED_LINKS)
    audit = {"enabled": True, "added": 0, "links": 0, "limited": False}
    if not limit:
        audit["limited"] = True
        return passages, audit
    reader = SourceContext(retriever, query, question, audience=audience, intent=intent,
                           concepts=concepts, question_profile=question_profile)
    reader.result = {passage.id: passage for passage in passages}
    original_ids = set(reader.result)
    reader.reserve = max(0, len(reader.result) + limit - settings.AI_LAB_SOURCE_CONTEXT_MAX_PASSAGES)
    article_ids = {passage.article_id for passage in passages}
    section_keys = {(passage.article_id, passage.target.get("params", {}).get("sectionId"))
                    for passage in passages if not passage.media}
    media_keys = [passage.media[0].get("key", "") for passage in passages if passage.media and passage.media]

    def avoided(parent, label):
        if not label:
            return False
        lowered, target = (parent.text or "").lower(), label.lower()
        index = lowered.find(target)
        while index >= 0:
            left = max(lowered.rfind(mark, 0, index) for mark in ".!?\n")
            ends = [pos for pos in (lowered.find(mark, index + len(target)) for mark in ".!?\n") if pos >= 0]
            right = min(ends) if ends else len(lowered)
            if re.search(r"\b(?:avoid(?:ed)?|contraindicat\w*|not recommended|do not use|should not be used)\b",
                         lowered[left + 1:right + 1]):
                return True
            index = lowered.find(target, index + len(target))
        return False

    profile = question_profile or {}
    groups = evidence.condition_groups(profile)
    group_stems = evidence.condition_stems(groups) if len(groups) > 1 else []
    condition_words = set()
    for row in profile.get("conditions", ()) or ():
        if isinstance(row, dict) and row.get("status") != "excluded":
            name = row.get("name") or ""
        else:
            name = row if isinstance(row, str) else ""
        condition_words.update(word for word in lexical.tokens(str(name)) if word not in lexical.STOP_WORDS)
    scope_words = set(reader.concepts) | condition_words
    comparative = len(group_stems) > 1 and bool(scope_words)
    context_intents = set(reader.context.intents)
    diagnostic_only = (bool({"diagnosis", "differential"} & context_intents)
                       and not bool({"treatment", "drug_therapy", "dose", "renal_dose",
                                     "prevention", "interactions"} & context_intents))
    THERAPY_LINK = re.compile(
        r"\b(?:treatment|management|prevention|prophylaxis|dosing|dosage|administration|"
        r"screening|complications|prognosis|follow[- ]?up|monitoring|immunization|vaccin\w*)\b", re.I)
    DIAGNOSTIC_LINK = re.compile(
        r"\b(?:diagnos\w*|differential|clinical (?:features|manifestations|presentation|course)|"
        r"symptoms|signs|evaluation|criteria|otoscop\w*|tympanometr\w*|presentation)\b", re.I)

    def target_relevant(link, parent):
        if diagnostic_only and link.get("kind") != "graphic":
            label = link.get("label", "")
            target_id = link.get("target_id", "")
            target_title = ""
            if target_id and target_id != parent.article_id:
                target = reader.article(str(target_id))
                if target is not None:
                    target_title = target.title
            if not DIAGNOSTIC_LINK.search(label + " " + target_title) and THERAPY_LINK.search(
                    label + " " + target_title):
                return False
        if not comparative:
            return True
        label_words = set(lexical.tokens(link.get("label", "")))
        target_id = link.get("target_id", "")
        title_words = set()
        if target_id and target_id != parent.article_id:
            target = reader.article(str(target_id))
            if target is not None:
                title_words = set(lexical.tokens(target.title))
        else:
            title_words = set(lexical.tokens(parent.title))
        heading_words = set()
        section_id = link.get("section_id", "")
        if section_id:
            article = reader.article(parent.article_id)
            if article is not None:
                for section in reader.sections(article):
                    if section.source_id == section_id:
                        heading_words.update(lexical.tokens(" ".join(section.heading_path or [section.heading])))
                        break
        return bool(scope_words & (label_words | title_words | heading_words))

    def bucket_of(parent):
        if not comparative:
            return parent.article_id
        stems = evidence.passage_stems(parent)
        for index, stems_group in enumerate(group_stems):
            if stems_group <= stems:
                return index
        return "other"

    candidates = []
    for order, parent in enumerate(passages):
        if parent.media:
            continue
        article = reader.article(parent.article_id)
        if article is None:
            continue
        if parent.article_id not in reader.links:
            with telemetry.operation("source_links"):
                reader.links[parent.article_id] = source_links.load(article)
        anchor = parent.target.get("params", {}).get("searchAnchor")
        for link in reader.links[parent.article_id].get(anchor, []):
            kind = link["kind"]
            if kind == "article" and link.get("target_id") in article_ids:
                continue
            if kind == "graphic" and any(key.startswith("graphic-" + link.get("target_id", "") + "-")
                                         for key in media_keys):
                continue
            if kind == "section" and (parent.article_id, link.get("section_id", "")) in section_keys:
                continue
            if kind == "article" and link.get("target_id") == parent.article_id and link.get("section_id") \
                    and (parent.article_id, link["section_id"]) in section_keys:
                continue
            if reader.regimen and link.get("drug") and avoided(parent, link.get("label", "")):
                continue
            if not target_relevant(link, parent):
                continue
            priority = 0 if kind == "graphic" else 1 if kind == "article" else 2
            score = lexical.heading_score(parent.section, parent.heading_path, reader.context)
            candidates.append((priority, -score, order, parent, link))
    candidates.sort(key=lambda item: item[:3])
    if comparative:
        # Follow links from every named condition's evidence in turn; otherwise
        # one condition's tables and links consume the whole linked budget.
        buckets, bucket_order = {}, []
        for item in candidates:
            bucket = bucket_of(item[3])
            if bucket not in buckets:
                buckets[bucket] = []
                bucket_order.append(bucket)
            buckets[bucket].append(item)
        balanced, positions = [], [0] * len(bucket_order)
        while any(positions[index] < len(buckets[bucket])
                  for index, bucket in enumerate(bucket_order)):
            for index, bucket in enumerate(bucket_order):
                if positions[index] < len(buckets[bucket]):
                    balanced.append(buckets[bucket][positions[index]])
                    positions[index] += 1
        candidates = balanced
    counts = {"section": 0, "article": 0, "graphic": 0}
    for _, _, _, parent, link in candidates:
        if audit["added"] >= limit:
            audit["limited"] = True
            break
        before = set(reader.result)
        reader.follow(parent, link, counts)
        new_ids = set(reader.result) - before
        if new_ids:
            audit["added"] += len(new_ids)
            audit["links"] += 1
    audit["limited"] = audit["limited"] or bool(reader.stats.get("limited"))
    additions = [passage for identifier, passage in reader.result.items() if identifier not in original_ids]
    return [*passages, *additions], audit


def expand(retriever, passages, question, query, *, audience, intent, concepts, question_profile=None):
    if not settings.AI_LAB_SOURCE_CONTEXT_ENABLED or not passages:
        return passages, {"enabled": False}
    reader = SourceContext(retriever, query, question, audience=audience, intent=intent, concepts=concepts,
                           question_profile=question_profile)
    result, audit = reader.expand(passages)
    return result, {"enabled": True, **audit}
