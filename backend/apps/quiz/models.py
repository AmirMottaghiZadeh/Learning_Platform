from django.conf import settings
from django.db import models

from .sections import CARD_SECTIONS, SECTION_CHOICES

COUNT_CHOICES = [5, 10, 15, 20]

# Clinical question fields shared with the authored study-content dataset.
# Question topics from the study_content pipeline that are not card sections.
EXTRA_QUESTION_TOPICS = [
    ("adverse_effect", "عوارض جانبی", "Adverse effects", "caution"),
    ("dosing", "دوز بندی", "Dosing", "info"),
    ("class_level", "مقایسه در گروه دارویی", "Within the drug class", "info"),
    ("pregnancy", "بارداری و شیردهی", "Pregnancy and lactation", "special"),
    ("counseling", "مشاوره به بیمار", "Patient counseling", "info"),
    ("monitoring", "پایش", "Monitoring", "info"),
]
BANK_FIELD_CHOICES = SECTION_CHOICES + [(k, en) for k, _fa, en, _t in EXTRA_QUESTION_TOPICS]

# The clinical fields the bank was built from before the flashcard sections
# -- still valid on QuizQuestion so past sessions keep their field tag.
LEGACY_FIELD_CHOICES = [
    ("indications_and_usage", "Indication"),
    ("adverse_reactions", "Adverse reactions"),
    ("warnings", "Warnings"),
    ("contraindications", "Absolute contraindication"),
    ("dosage_and_administration", "Dosing"),
]

# field -> (fa label, tone) -- tone matches the frontend's SectionTone /
# toneColors(), matching the clinical reader.
FIELD_META = {
    **{key: (fa, tone) for key, fa, _en, tone in CARD_SECTIONS},
    **{key: (fa, tone) for key, fa, _en, tone in EXTRA_QUESTION_TOPICS},
    "indications_and_usage": ("اندیکاسیون", "info"),
    "adverse_reactions": ("عوارض جانبی", "caution"),
    "warnings": ("هشدار", "caution"),
    "contraindications": ("منع مطلق", "deny"),
    "dosage_and_administration": ("دوز بندی", "info"),
}

DIFFICULTY_CHOICES = [
    ("medium", "Medium"),
    ("hard", "Hard"),
]

# QuizSession.category sentinel for a single-drug self-test (started from
# the end of that drug's lesson page) -- not a study-topic key, so
# mastery_selectors excludes it from the per-topic mastery map rather than
# showing a bogus "drug" topic row on the quiz overview screen.
DRUG_SESSION_CATEGORY = "drug"

MATCH_KIND_CHOICES = [
    ("stem", "Stem"),
    ("answer", "Correct answer"),
    ("options", "Options only"),
    ("none", "No drug"),
]


class McqaQuestion(models.Model):
    """One pharmacology question from the MedMCQA reference file.

    `correct_index` is zero-based and comes from the raw `cop` (one-based)
    minus one -- see apps.quiz.mcqa_matching and the build command.
    """

    uid = models.CharField(max_length=64, unique=True)
    question_fa = models.TextField()
    options_fa = models.JSONField(default=list)
    options_en = models.JSONField(default=list, blank=True)
    correct_index = models.PositiveSmallIntegerField()
    question_en = models.TextField(blank=True, default="")
    explanation_en = models.TextField(blank=True, default="")
    source_topic = models.CharField(max_length=120, blank=True, default="")
    atc_l2 = models.CharField(max_length=3, blank=True, default="", db_index=True)
    drug_names = models.JSONField(default=list, blank=True)
    match_kind = models.CharField(max_length=8, choices=MATCH_KIND_CHOICES, default="none")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.uid


class QuizSession(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_sessions",
    )
    # A clinical study-topic key from apps.lessons.data.study_topics (the
    # same taxonomy the Lessons tab browses by) -- no longer a small fixed
    # enum, since the question source is now the ingredient-level bank, not
    # a handful of hardcoded ATC-letter buckets. Validated against the real
    # topic list in QuizStartSerializer, not here.
    category = models.CharField(max_length=32)
    # Which question pool this session was built from: the AI-written bank
    # (reached only from a monograph's self-test) or the MedMCQA reference
    # file (the app's own quiz box and the study plan's chapter quizzes).
    source = models.CharField(
        max_length=8, choices=[("bank", "Bank"), ("mcqa", "MedMCQA")], default="bank"
    )
    # An optional ATC L2 chapter within that topic, to narrow the pool
    # further (e.g. just "C03" instead of every antihypertensive class).
    atc_code = models.CharField(max_length=8, blank=True)
    question_count = models.PositiveSmallIntegerField()
    score = models.PositiveSmallIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"quiz<{self.user_id}> {self.category} {self.score}/{self.question_count}"

    @property
    def is_finished(self):
        return self.finished_at is not None


class BankQuestion(models.Model):
    """A rule-based (no LLM) MCQ pre-generated from one ingredient's clinical
    profile -- see apps.quiz.bank_generator. Persistent and reusable across
    sessions: apps.quiz.bank_selectors samples from here (filtered to a
    clinical study topic / ATC chapter) to build each QuizSession's
    questions, rather than generating them live.
    """

    ingredient = models.ForeignKey(
        "drugs.Ingredient", on_delete=models.CASCADE, related_name="bank_questions"
    )
    field = models.CharField(max_length=40, choices=BANK_FIELD_CHOICES)
    prompt_fa = models.TextField()
    options_fa = models.JSONField(default=list)
    correct_index = models.PositiveSmallIntegerField()
    # English side and the teaching text -- filled by import_study_content
    # (empty for the retired rule-based rows).
    prompt_en = models.TextField(blank=True, default="")
    options_en = models.JSONField(default=list, blank=True)
    explanation_fa = models.TextField(blank=True, default="")
    explanation_en = models.TextField(blank=True, default="")
    # study_content question id, so a re-import can find its own rows.
    source_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    # Rule-based, not a quality guess: "hard" means every distractor was
    # drawn from an ingredient in the subject's own ATC subclass (so picking
    # the right answer takes knowing the specific fact, not just recognizing
    # an unrelated drug class); "medium" means at least one was. A question
    # whose distractors are all from unrelated classes doesn't get generated
    # at all -- see apps.quiz.bank_generator.
    difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, default="medium")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["ingredient", "field"])]

    def __str__(self):
        return f"{self.ingredient_id}:{self.field} {self.prompt_fa[:40]}"


class QuizQuestion(models.Model):
    session = models.ForeignKey(
        QuizSession, on_delete=models.CASCADE, related_name="questions"
    )
    order = models.PositiveSmallIntegerField()
    # Keep the complete bank prompts, including long clinical scenarios.
    prompt_fa = models.TextField()
    prompt_en = models.TextField()
    options_fa = models.JSONField(default=list)
    options_en = models.JSONField(default=list)
    correct_index = models.PositiveSmallIntegerField()
    subject_slug = models.CharField(max_length=280, blank=True)
    # Which clinical field this question was drawn from -- drives the
    # field tag on the question card and the results' per-field breakdown.
    # Blank for anything not sourced from the bank.
    field = models.CharField(
        max_length=40, choices=BANK_FIELD_CHOICES + LEGACY_FIELD_CHOICES, blank=True
    )
    # The bank row this question was copied from, so the "explain more"
    # panel can pull sibling facts about the same (ingredient, field) --
    # null if that row is later deleted (a bank rebuild), or for questions
    # not sourced from the bank.
    bank_question = models.ForeignKey(
        BankQuestion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # The MedMCQA reference row this question was copied from, when the
    # session's source is "mcqa" -- drives the source explanation shown
    # after answering.
    mcqa_question = models.ForeignKey(
        McqaQuestion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "order"], name="quiz_unique_session_order"
            ),
        ]


class QuizAnswer(models.Model):
    question = models.OneToOneField(
        QuizQuestion, on_delete=models.CASCADE, related_name="answer"
    )
    selected_index = models.PositiveSmallIntegerField()
    is_correct = models.BooleanField()
    answered_at = models.DateTimeField(auto_now_add=True)
    client_answered_at = models.DateTimeField(null=True, blank=True)


class StudyFact(models.Model):
    """Shared authored clinical facts used by the question-bank import/export."""

    LANG_CHOICES = [("fa", "Persian"), ("en", "English")]

    ingredient = models.ForeignKey(
        "drugs.Ingredient",
        on_delete=models.CASCADE,
        related_name="study_facts",
    )
    section = models.CharField(max_length=20, choices=SECTION_CHOICES)
    lang = models.CharField(max_length=2, choices=LANG_CHOICES)
    # Source order within (ingredient, section, lang).
    order = models.PositiveSmallIntegerField()
    text = models.TextField()

    class Meta:
        db_table = "flashcards_flashcardfact"  # Preserve existing shared source content.
        ordering = ["ingredient_id", "section", "lang", "order"]
        constraints = [
            models.UniqueConstraint(
                fields=["ingredient", "section", "lang", "order"],
                name="flashcards_unique_fact_slot",
            ),
        ]
        indexes = [
            models.Index(fields=["section", "lang"], name="flashcards_fact_section_idx"),
        ]

    def __str__(self):
        return f"{self.ingredient_id}:{self.section}:{self.lang}#{self.order}"
