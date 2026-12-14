# آزمون فارماکولوژی MedMCQA — نقشهٔ اجرا

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** باکس آزمون اپ را از بانک AI به ۱۴٬۰۰۱ سؤال فارماکولوژی MedMCQA با دسته‌بندی دارو/ATC منتقل کند و بانک AI را فقط از انتهای مونوگراف با اطلاع‌رسانی در دسترس بگذارد.

**Architecture:** سؤال‌ها روی لپ‌تاپ از داده خام ساخته و در یک فایل مرجع (`mcqa_pharm.db`) بسته‌بندی می‌شوند؛ سرور آن را در جدول `quiz.McqaQuestion` ایمپورت می‌کند. آزمون‌ها همان `QuizSession`/`QuizQuestion` فعلی‌اند با فیلد `source`؛ متن سؤال در هر آزمون کپی می‌شود.

**Tech Stack:** Django 5.1 + DRF، PostgreSQL، SQLite مرجع، Expo/React Native + TypeScript.

**Spec:** `docs/54-mcqa-pharmacology-exam.fa.md`

## Global Constraints

- کلید پاسخ فقط از `cop` فایل‌های خام `medmcqa/raw/{train,dev}.json`؛ `questions.db.correct` و `answer_text` هرگز خوانده نمی‌شوند. `cop` یک‌پایه است: گزینهٔ درست = `options[cop - 1]`.
- `questions.db` و `translations.db` منبع دست‌نخورده می‌مانند.
- فقط سؤالی وارد فایل مرجع می‌شود که ترجمهٔ فارسی دارد و `cop` در بازهٔ ۱..۴ دارد.
- همهٔ دستورهای Django با `EMAIL_CREDENTIALS_FILE=""` اجرا می‌شوند (فایل محرمانهٔ ایمیل در این محیط موجود نیست).
- متن‌های کاربری فارسی و انگلیسی هر دو اضافه می‌شوند؛ `fa` کلید مرجع است.
- هیچ تغییری در محتوای یا ساختار `BankQuestion` و سؤال‌های AI داده نمی‌شود.
- برچسب منبع در UI: «MedMCQA»، نه USMLE.

## Review Focus

- سؤال بدون ترجمه یا با گزینهٔ خالی: باید کنار گذاشته شود و در گزارش شمرده شود، نه اینکه ردیف ناقص وارد آزمون شود.
- `cop` غایب/خارج از ۱..۴ یا `source_id` بی‌ردیف در فایل خام: باید رد شود و اجرا نشکند.
- اجرای دوبارهٔ ایمپورت یا فایل مرجع ناقص: نباید آزمون‌های موجود یا ردیف‌های سالم قبلی را از بین ببرد.
- نمونه‌گیری: یک سؤال نباید دو بار در یک آزمون بیاید، حتی وقتی `count` از استخر بزرگ‌تر است.
- فصل قفل‌شده: درخواست مستقیم `start` باید ۴۰۲ بدهد، نه فقط دکمهٔ UI غیرفعال شود.

---

### Task 1: مدل `McqaQuestion` و منبع آزمون

**Files:**
- Modify: `backend/apps/quiz/models.py`
- Create: `backend/apps/quiz/migrations/0012_mcqaquestion.py` (با `makemigrations`)
- Modify: `backend/apps/quiz/admin.py`
- Test: `backend/apps/quiz/tests_mcqa.py`

**Interfaces:**
- Produces: `McqaQuestion` با فیلدهای `uid, question_fa, options_fa, options_en, correct_index, question_en, explanation_en, source_topic, atc_l2, drug_names, match_kind, created_at`؛ `QuizSession.source` (`"bank"` پیش‌فرض، `"mcqa"`)؛ `QuizQuestion.mcqa_question` (FK اختیاری `SET_NULL`).

- [ ] **Step 1: تست شکست‌خورده را بنویس**

```python
# backend/apps/quiz/tests_mcqa.py
from django.test import TestCase
from .models import McqaQuestion, QuizSession, QuizQuestion


class McqaModelTests(TestCase):
    def test_question_keeps_options_and_zero_based_key(self):
        q = McqaQuestion.objects.create(
            uid="medmcqa:train:1", question_fa="کدام؟",
            options_fa=["الف", "ب", "ج", "د"], options_en=["a", "b", "c", "d"],
            correct_index=1, atc_l2="C01", match_kind="answer",
        )
        self.assertEqual(q.options_fa[1], "ب")
        self.assertEqual(q.options_en[1], "b")
        self.assertEqual(q.atc_l2, "C01")

    def test_session_source_defaults_to_bank(self):
        self.assertEqual(QuizSession._meta.get_field("source").default, "bank")

    def test_quiz_question_can_point_at_an_mcqa_row(self):
        self.assertIsNone(QuizQuestion._meta.get_field("mcqa_question").null)
        self.assertEqual(QuizQuestion._meta.get_field("mcqa_question").remote_field.model, McqaQuestion)
```

- [ ] **Step 2: اجرا و دیدن شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa -v 2`
Expected: FAIL با `ImportError: cannot import name 'McqaQuestion'`.

- [ ] **Step 3: مدل‌ها را اضافه کن**

در `models.py`:

```python
MATCH_KIND_CHOICES = [("stem", "Stem"), ("answer", "Correct answer"), ("options", "Options only"), ("none", "No drug")]

class McqaQuestion(models.Model):
    """One pharmacology question from the MedMCQA reference file. `correct_index`
    is zero-based and comes from the raw `cop` (one-based) minus one."""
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
```

در `QuizSession`: `source = models.CharField(max_length=8, choices=[("bank", "Bank"), ("mcqa", "MedMCQA")], default="bank")`.

در `QuizQuestion`: `mcqa_question = models.ForeignKey(McqaQuestion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")`.

- [ ] **Step 4: مهاجرت و تست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py makemigrations quiz --name mcqaquestion`
Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa -v 2`
Expected: PASS.

- [ ] **Step 5: ادمین و کامیت**

در `admin.py`:

```python
@admin.register(McqaQuestion)
class McqaQuestionAdmin(admin.ModelAdmin):
    list_display = ["uid", "atc_l2", "match_kind", "source_topic"]
    list_filter = ["atc_l2", "match_kind"]
    search_fields = ["uid", "question_fa", "question_en"]
```

```bash
git add backend/apps/quiz/models.py backend/apps/quiz/migrations backend/apps/quiz/admin.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): add McqaQuestion and a quiz source field"
```

---

### Task 2: ماژول تطبیق دارو/ATC

**Files:**
- Create: `backend/apps/quiz/mcqa_matching.py`
- Test: `backend/apps/quiz/tests_mcqa.py` (کلاس جدید)

**Interfaces:**
- Produces:
  - `SALT_WORDS: frozenset[str]`
  - `primary_l2_codes(codes: Iterable[str]) -> frozenset[str]`
  - `class DrugMatcher: __init__(self, ingredients: Iterable[tuple[str, Iterable[str]]]); match(self, text: str) -> set[str]`
  - `@dataclass(frozen=True) class MatchResult: atc_l2: str; drug_names: tuple[str, ...]; match_kind: str`
  - `classify_question(*, question: str, options: list[str], correct_index: int, matcher: DrugMatcher, l2_frequency: dict[str, int]) -> MatchResult`

- [ ] **Step 1: تست‌های شکست‌خورده**

```python
class McqaMatchingTests(TestCase):
    def setUp(self):
        self.matcher = DrugMatcher([
            ("phenytoin", {"N03"}), ("ethosuximide", {"N03"}),
            ("metoprolol", {"C07"}), ("propranolol", {"C07"}),
            ("indomethacin", {"M01", "M02", "M04", "C01", "A01", "B01"}),
            ("timolol", {"C07", "S01"}),
            ("lithium carbonate", {"N05"}),
        ])
        self.freq = {"N03": 2, "C07": 2, "M01": 1, "S01": 1, "N05": 1}

    def test_matches_word_boundaries_and_salt_alias(self):
        self.assertEqual(self.matcher.match("Lithium is used here"), {"lithium carbonate"})
        self.assertEqual(self.matcher.match("phenytoins"), {"phenytoin"})
        self.assertEqual(self.matcher.match("metoprololol"), set())

    def test_stem_drug_wins_over_options(self):
        r = classify_question(question="Metoprolol is preferred over propranolol because",
                              options=["a", "b", "c", "d"], correct_index=0,
                              matcher=self.matcher, l2_frequency=self.freq)
        self.assertEqual((r.atc_l2, r.match_kind), ("C07", "stem"))

    def test_correct_option_is_used_when_the_stem_has_no_drug(self):
        r = classify_question(question="The drug used in petit mal is",
                              options=["Phenytoin", "Ethosuximide", "x", "y"], correct_index=1,
                              matcher=self.matcher, l2_frequency=self.freq)
        self.assertEqual((r.atc_l2, r.match_kind), ("N03", "answer"))
        self.assertEqual(r.drug_names, ("ethosuximide",))

    def test_majority_atc_section_picks_the_drug_class(self):
        r = classify_question(question="Which is uricosuric", options=["a", "b", "c", "Indomethacin"],
                              correct_index=3, matcher=self.matcher, l2_frequency=self.freq)
        self.assertEqual(r.atc_l2, "M01")

    def test_ophthalmic_code_is_dropped_without_eye_context(self):
        r = classify_question(question="Timolol causes bronchospasm", options=["a", "b", "c", "d"],
                              correct_index=0, matcher=self.matcher, l2_frequency=self.freq)
        self.assertEqual(r.atc_l2, "C07")

    def test_no_known_drug_gives_the_general_bucket(self):
        r = classify_question(question="Schizophrenia is treated by", options=["a", "b", "c", "d"],
                              correct_index=0, matcher=self.matcher, l2_frequency=self.freq)
        self.assertEqual((r.atc_l2, r.match_kind, r.drug_names), ("", "none", ()))
```

- [ ] **Step 2: اجرا و شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaMatchingTests -v 2`
Expected: FAIL با `ModuleNotFoundError: apps.quiz.mcqa_matching`.

- [ ] **Step 3: پیاده‌سازی**

در `mcqa_matching.py`: واژه‌نامه از نام کامل کوچک‌شده + نام بدون نمک + واژهٔ اولِ بدون‌نمک؛ regex مرز کلمه با `re.escape` و `\s+`؛ `match` مجموعهٔ نام‌های کامل (نه alias) را برمی‌گرداند. `classify_question` وزن‌ها را ۳/۲/۱ می‌دهد، کدهای `S`/`D` را جز با `TOPICAL_RE` دور می‌ریزد، فصل با بیشترین امتیاز و در تساوی با `-l2_frequency` و سپس کد را برمی‌گرداند. `match_kind` از منبع شاهد برنده می‌آید: `stem`، سپس `answer`، سپس `options`، وگرنه `none`.

- [ ] **Step 4: تست سبز**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaMatchingTests -v 2`
Expected: PASS.

- [ ] **Step 5: کامیت**

```bash
git add backend/apps/quiz/mcqa_matching.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): classify MedMCQA questions by drug and ATC"
```

---

### Task 3: دستور ساخت فایل مرجع `build_mcqa_pharm_db`

**Files:**
- Create: `backend/apps/quiz/mcqa_reference.py` (SCHEMA و `export_rows`)
- Create: `backend/apps/quiz/management/commands/build_mcqa_pharm_db.py`
- Test: `backend/apps/quiz/tests_mcqa.py`

**Interfaces:**
- Produces: `mcqa_reference.DATASET = "mcqa_pharm"`، `SCHEMA` با جدول `question` (ستون‌های Task 1 منهای `created_at`)، `export_rows(conn, rows: Iterable[dict]) -> int`، و دستور `build_mcqa_pharm_db` با آرگومان‌های `--questions`, `--translations`, `--raw-dir`, `--out`, `--upload`.

- [ ] **Step 1: تست شکست‌خورده**

یک fixture موقت می‌سازد: `questions.db` کوچک (سه سؤال pharm + یک غیرpharm: یکی با ترجمه و `cop` ۳، یکی بی‌ترجمه، یکی با ترجمه ولی بی‌ردیف در فایل خام)، `translations.db` مطابق همان، و `train.json` با `cop` ۳ برای اولی و `cop` ۴ برای دومی؛ دو `Ingredient` با ATC. سپس:

```python
call_command("build_mcqa_pharm_db", questions=..., translations=..., raw_dir=..., out=tmp)
conn = sqlite3.connect(path)
row = conn.execute("select correct_index from question where uid=?", (uid,)).fetchone()
self.assertEqual(row[0], 2)          # cop=3 -> index 2
self.assertEqual(conn.execute("select count(*) from question").fetchone()[0], 1)  # بی‌ترجمه رد می‌شود
```

- [ ] **Step 2: اجرا و شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaBuildTests -v 2`
Expected: FAIL با `Unknown command: 'build_mcqa_pharm_db'`.

- [ ] **Step 3: پیاده‌سازی**

دستور: خواندن سؤال‌های `source='medmcqa' and is_pharmacology=1`، join با ترجمه‌ها، خواندن `cop` از `train.json` و `dev.json` (کلید `id`)، رد ردیف بدون ترجمه یا بدون `cop`، ساخت `DrugMatcher` از `Ingredient.objects.prefetch_related("atc_codes")` با `primary_l2_codes`، فراخوانی `classify_question`، و نوشتن با `reference_db.writing(path, "mcqa_pharm")` + `record_counts`. در پایان گزارش بده: تعداد هر `match_kind`، تعداد هر فصل، ۱۰ فصل پرتراکم، و شمار ردیف‌های ردشده با دلیل.

- [ ] **Step 4: تست سبز**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaBuildTests -v 2`
Expected: PASS.

- [ ] **Step 5: اجرای واقعی و ثبت اعداد**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py build_mcqa_pharm_db`
Expected: فایل در `/home/amir/Documents/pharmenta-reference-data/mcqa_pharm.db`؛ تعداد ردیف باید ۱۴٬۰۰۱ منهای ردیف‌های بدون ترجمه باشد و گزارش پوشش در خروجی چاپ شود. اعداد نهایی در `docs/54` ثبت می‌شوند.

- [ ] **Step 6: کامیت**

```bash
git add backend/apps/quiz/mcqa_reference.py backend/apps/quiz/management/commands/build_mcqa_pharm_db.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): build the MedMCQA pharmacology reference file"
```

---

### Task 4: دستور ایمپورت `import_mcqa_db`

**Files:**
- Modify: `backend/apps/quiz/mcqa_reference.py` (تابع `load`)
- Create: `backend/apps/quiz/management/commands/import_mcqa_db.py`
- Test: `backend/apps/quiz/tests_mcqa.py`

**Interfaces:**
- Consumes: `mcqa_reference.SCHEMA`, `export_rows` از Task 3؛ `ReferenceImportCommand` از `apps.core.management.reference_import`.
- Produces: `mcqa_reference.load(conn, meta, *, prune=False, log=print) -> dict`؛ دستور `import_mcqa_db --source PATH [--prune] [--dry-run]`.

- [ ] **Step 1: تست شکست‌خورده**

```python
def test_import_is_idempotent_and_prunes(self):
    # فایل با دو ردیف ساخته می‌شود؛ دو بار ایمپورت؛ شمارش ۲ می‌ماند؛
    # با --prune و فایل یک‌ردیفی، ردیف حذف‌شده پاک می‌شود.
    self.assertEqual(McqaQuestion.objects.count(), 2)
```

همچنین تست کنید که فایلِ با `count.question` نادرست، `CommandError` می‌دهد و ردیف‌های قبلی دست‌نخورده می‌مانند.

- [ ] **Step 2: اجرا و شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaImportTests -v 2`
Expected: FAIL با `Unknown command: 'import_mcqa_db'`.

- [ ] **Step 3: پیاده‌سازی**

`load` داخل `transaction.atomic` upsert بر اساس `uid`، بررسی `expected_count(meta, "question")`، و در صورت `prune` حذف ردیف‌های غایب. دستور از `ReferenceImportCommand` ارث می‌برد و `dataset = mcqa_reference.DATASET`.

- [ ] **Step 4: تست سبز**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaImportTests -v 2`
Expected: PASS.

- [ ] **Step 5: کامیت**

```bash
git add backend/apps/quiz/mcqa_reference.py backend/apps/quiz/management/commands/import_mcqa_db.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): import the MedMCQA reference file into Postgres"
```

---

### Task 5: درخت دسته‌بندی و قفل‌ها

**Files:**
- Modify: `backend/apps/quiz/views.py`
- Modify: `backend/apps/quiz/urls.py`
- Modify: `backend/apps/quiz/serializers.py`
- Modify: `backend/apps/billing/enforcement.py` (تابع عمومی `is_content_locked`)
- Test: `backend/apps/quiz/tests_mcqa.py`

**Interfaces:**
- Produces: `GET /quiz/mcqa/tree/` → `{"groups": [{"code","name_fa","name_en","category_code","category_name_fa","category_name_en","subgroups":[{"code","name_fa","name_en","total","done","question_count","locked"}]}]}`؛ `GENERAL_TOPIC_KEY = "general-pharmacology"` در `apps.quiz.views`.

**Spec deviation:** سند طرح یک اندپوینت `preview` با `source=mcqa` هم پیش‌بینی کرده بود؛ این نقشه آن را نمی‌سازد، چون `tree` خودش `question_count` هر فصل را دارد و صفحهٔ انتخاب به فراخوانی جداگانهٔ پیش‌نمایش نیاز ندارد. این انحراف در Task 11 در `docs/54` ثبت می‌شود.

- [ ] **Step 1: تست شکست‌خورده**

با ۳ `McqaQuestion` (دو تا `C07`، یکی `C03`، یکی `atc_l2=""`): پاسخ `tree` فقط فصل‌های دارای سؤال را دارد، `question_count` درست است، گروه `general-pharmacology` با یک زیرگروه `code=""` و شمار ۱ آمده، و فصل قفل‌شده `locked: true` است (با mock کردن `is_content_locked`).

- [ ] **Step 2: اجرا و شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaTreeTests -v 2`
Expected: FAIL با 404.

- [ ] **Step 3: پیاده‌سازی**

`McqaTreeView` شمار هر `atc_l2` را با `values("atc_l2").annotate(Count("id"))` می‌گیرد، `lesson_groups(user=None)` را فیلتر می‌کند، `locked` را از `is_content_locked(request.user, SCOPE_ATC_PREFIX, code)` پر می‌کند، و باکت عمومی را اضافه می‌کند. در `enforcement.py`:

```python
def is_content_locked(user, scope_type: str, value: str) -> bool:
    if user is None or not user.is_authenticated or user.is_staff or not config.current().enforcement:
        return False
    return bool(services.content_lock(user, scope_type, value))
```

- [ ] **Step 4: تست سبز**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaTreeTests -v 2`
Expected: PASS.

- [ ] **Step 5: کامیت**

```bash
git add backend/apps/quiz/views.py backend/apps/quiz/urls.py backend/apps/quiz/serializers.py backend/apps/billing/enforcement.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): serve the MedMCQA chapter tree with lock flags"
```

---

### Task 6: شروع آزمون mcqa، پاسخ و پایان

**Files:**
- Modify: `backend/apps/quiz/views.py`
- Modify: `backend/apps/quiz/serializers.py`
- Test: `backend/apps/quiz/tests_mcqa.py`

**Interfaces:**
- Consumes: `McqaQuestion` (Task 1)، `GENERAL_TOPIC_KEY` (Task 5).
- Produces: `QuizStartSerializer.source` (`bank`|`mcqa`، پیش‌فرض `bank`)؛ `QuizSession.source` در پاسخ `QuizSessionSerializer`؛ `QuizAnswerOutSerializer.explanation: str`.

- [ ] **Step 1: تست شکست‌خورده**

- `POST /quiz/start/ {source:"mcqa", category:"cardio", atc_code:"C07", count:5}` با ۵ سؤال `C07` → ۲۰۱، `source=="mcqa"`، `questions[*].prompt_fa` از `McqaQuestion`، و `correct_index` با `cop` هم‌خوان.
- همان درخواست با استخری بزرگ‌تر از ۵ سؤال: هر ۵ `id` یکتا باشند (تکرار نباشد).
- درخواست با `count` بزرگ‌تر از استخر → ۴۲۲.
- درخواست فصل قفل‌شده → ۴۰۲.
- `POST /quiz/<id>/answer/` برای سؤال mcqa → `explanation` برابر `explanation_en`.
- `POST /quiz/<id>/finish/` → `by_field == []` و نمره درست.
- مرور اشتباهات یک آزمون mcqa → سشن جدید با `source=="mcqa"`.

- [ ] **Step 2: اجرا و شکست**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa.McqaStartTests -v 2`
Expected: FAIL (۴۰۰ `INVALID_CATEGORY` یا نبود `explanation`).

- [ ] **Step 3: پیاده‌سازی**

در `QuizStartView` شاخهٔ `source == "mcqa"`: انتخاب استخر با `atc_code` یا `GENERAL_TOPIC_KEY` یا فصل‌های موضوع؛ `random.sample` بدون تکرار؛ `require_topic_content`/`require_atc_content`؛ ساخت `QuizSession(source="mcqa", ...)` و `QuizQuestion` با `mcqa_question=q` و `field=""` و `options_en=q.options_en or q.options_fa`. در `QuizAnswerView` فیلد `explanation` را از `question.mcqa_question.explanation_en` پر کن. در `QuizReviewMistakesView` مقدار `source` را کپی کن.

- [ ] **Step 4: تست سبز**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz.tests_mcqa -v 2`
Expected: PASS.

- [ ] **Step 5: کامیت**

```bash
git add backend/apps/quiz/views.py backend/apps/quiz/serializers.py backend/apps/quiz/tests_mcqa.py
git commit -m "feat(quiz): run quizzes from the MedMCQA source"
```

---

### Task 7: تایپ‌ها، API و متن‌های فرانت

**Files:**
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/api/endpoints.ts`
- Modify: `frontend/src/i18n/strings.ts`
- Test: `cd frontend && npm run typecheck`

**Interfaces:**
- Produces:
  - `McqaSubgroup extends Subgroup { question_count: number; locked: boolean }`
  - `McqaGroup extends Omit<LessonGroup, "subgroups"> { subgroups: McqaSubgroup[] }`
  - `McqaTree { groups: McqaGroup[] }`
  - `QuizSession.source: "bank" | "mcqa"` و `QuizAnswerResult.explanation: string`
  - `quizApi.mcqaTree(): Promise<McqaTree>`
  - `quizApi.start` با `source?: "bank" | "mcqa"` در هر دو شکل بدنه
  - کلیدهای `quizMcqaTitle`, `quizMcqaSource`, `quizGeneralTopic`, `quizLockedChapter`, `quizSelfTestNoticeTitle`, `quizSelfTestNoticeBody`, `quizSelfTestStart`, `quizSourceExplanation`

- [ ] **Step 1: پیاده‌سازی**

`types.ts` و `endpoints.ts` را طبق Interfaces بالا اضافه کن. `mcqaTree: () => apiClient.get<McqaTree>("/quiz/mcqa/tree/").then(r => r.data)`.

متن‌ها (fa): `quizMcqaTitle: "آزمون فارماکولوژی"`، `quizMcqaSource: "منبع سؤال‌ها: MedMCQA"`، `quizGeneralTopic: "فارماکولوژی عمومی"`، `quizLockedChapter: "قفل"`، `quizSelfTestNoticeTitle: "این سؤال‌ها ساختهٔ هوش مصنوعی‌اند"`، `quizSelfTestNoticeBody: "این ۵ سؤال با هوش مصنوعی و بر اساس همین مونوگراف ساخته شده‌اند؛ هدفشان فقط تثبیت و درک بهتر همین مونوگراف است، نه آزمون معتبر یا منبع بالینی."`، `quizSelfTestStart: "شروع خودارزیابی"`، `quizSourceExplanation: "توضیح منبع"`. معادل انگلیسی در بلوک `en`.

- [ ] **Step 2: بررسی**

Run: `cd frontend && npm run typecheck`
Expected: PASS.

- [ ] **Step 3: کامیت**

```bash
git add frontend/src/api/types.ts frontend/src/api/endpoints.ts frontend/src/i18n/strings.ts
git commit -m "feat(frontend): add MedMCQA quiz types, API and strings"
```

---

### Task 8: آزمون برنامهٔ مطالعه از mcqa

**Files:**
- Modify: `frontend/src/screens/QuizScreen.tsx`
- Test: `cd frontend && npm run typecheck`

**Interfaces:**
- Consumes: `quizApi.start` با `source` (Task 7).
- Produces: دکمهٔ «آزمون کوتاه فصل» برنامه `start.mutate({category:"", atc_code: planChapter, count:5, source:"mcqa"})` صدا می‌زند.

- [ ] **Step 1: تغییر**

در شاخهٔ `planChapter` مقدار `source: "mcqa"` اضافه شود؛ متن «آزمون کوتاه از همین فصل دارونامه» به «آزمون کوتاه از همین فصل (MedMCQA)» تغییر کند.

- [ ] **Step 2: بررسی**

Run: `cd frontend && npm run typecheck`
Expected: PASS.

- [ ] **Step 3: کامیت**

```bash
git add frontend/src/screens/QuizScreen.tsx
git commit -m "feat(quiz): point the study-plan quiz at the MedMCQA source"
```

---

### Task 9: `McqaSetup` و اتصال `QuizScreen`

**Files:**
- Create: `frontend/src/components/quiz/McqaSetup.tsx`
- Modify: `frontend/src/screens/QuizScreen.tsx`
- Modify: `frontend/src/components/HomeTileGrid.tsx` (برچسب تایل آزمون)
- Test: `cd frontend && npm run typecheck && npm run build:web`

**Interfaces:**
- Consumes: `quizApi.mcqaTree`، `groupByCategory`، تایپ‌های Task 8.
- Produces: `McqaSetup({ onStart: (category: string, atcCode: string, count: number) => void, pending: boolean, error?: string, initialSelection?: { category: string; atc_code: string; count: number }, onSelectionChange: () => void })` — همان قرارداد `QuizSetup`.

- [ ] **Step 1: پیاده‌سازی `McqaSetup`**

ساختار سه‌مرحله‌ای از `QuizSetup` الگو گرفته می‌شود: شبکهٔ دسته‌ها → فهرست موضوع‌ها → فصل‌ها با `question_count` و نشان قفل (غیرفعال) → چیپ‌های تعداد ۵/۱۰/۱۵/۲۰ (تعدادهای بزرگ‌تر از موجود غیرفعال) → دکمهٔ شروع. خط پایین صفحه: `t("quizMcqaSource")`. عنوان: `t("quizMcqaTitle")`.

- [ ] **Step 2: اتصال در `QuizScreen`**

جایگزینی `<QuizSetup .../>` با:

```tsx
<McqaSetup pending={start.isPending} initialSelection={lastSelection}
  onSelectionChange={() => { start.reset(); setInsufficientData(false); }}
  error={...}
  onStart={(category, atc_code, count) => { setLastSelection({ category, atc_code, count }); start.mutate({ category, atc_code, count, source: "mcqa" }); }} />
```

برچسب تایل خانه از `quizLabel` به `quizMcqaTitle` تغییر می‌کند (فقط در `STUDY_TILES`).

- [ ] **Step 3: نمایش توضیح منبع بعد از پاسخ**

در کارت بازخورد سؤال (جایی که `answerResult` رندر می‌شود) اگر `answerResult.explanation` ناتهی بود، زیر بازخورد یک بلوک با برچسب `t("quizSourceExplanation")` و متن انگلیسی توضیح اضافه کن. برای سؤال‌های بانک این فیلد خالی است و چیزی نمایش داده نمی‌شود.

- [ ] **Step 4: بررسی**

Run: `cd frontend && npm run typecheck && npm run build:web`
Expected: هر دو موفق.

- [ ] **Step 5: کامیت**

```bash
git add frontend/src/components/quiz/McqaSetup.tsx frontend/src/screens/QuizScreen.tsx frontend/src/components/HomeTileGrid.tsx
git commit -m "feat(frontend): browse and start MedMCQA pharmacology quizzes"
```

---

### Task 10: اطلاعیهٔ خودآزمایی مونوگراف

**Files:**
- Modify: `frontend/src/screens/QuizScreen.tsx`
- Test: `cd frontend && npm run typecheck && npm run build:web`

**Interfaces:**
- Consumes: `ingredientSlug`، کلیدهای Task 7.

- [ ] **Step 1: حذف شروع خودکار**

`useEffect` که با `ingredientSlug` بلافاصله `start.mutate()` می‌زد حذف می‌شود.

- [ ] **Step 2: صفحهٔ اطلاعیه**

در شاخهٔ `ingredientSlug && stage === "setup"` یک کارت با `quizSelfTestNoticeTitle`، `quizSelfTestNoticeBody`، و دکمهٔ `quizSelfTestStart` که `start.mutate()` را صدا می‌زند؛ دکمهٔ بازگشت به مونوگراف (`goBack`). حالت خطا/دادهٔ ناکافی مثل الان زیر همان کارت.

- [ ] **Step 3: بررسی**

Run: `cd frontend && npm run typecheck && npm run build:web`
Expected: موفق.

- [ ] **Step 4: کامیت**

```bash
git add frontend/src/screens/QuizScreen.tsx
git commit -m "feat(frontend): warn before the AI-written monograph self-test"
```

---

### Task 11: حذف `QuizSetup`، مستندات و بررسی نهایی

**Files:**
- Delete: `frontend/src/components/quiz/QuizSetup.tsx`
- Modify: `docs/54-mcqa-pharmacology-exam.fa.md` (وضعیت و اعداد نهایی)
- Modify: `docs/05-api.md` (مسیر `quiz/mcqa/tree/` و پارامتر `source`)
- Modify: `docs/07-data.md` (دو دستور جدید)
- Test: کل تست‌های بک‌اند و فرانت

**Interfaces:**
- Consumes: همهٔ تسک‌های قبل.

- [ ] **Step 1: حذف کد مرده**

`QuizSetup.tsx` حذف و همهٔ importهایش پاک شود (`grep -rn "QuizSetup" frontend/src`).

- [ ] **Step 2: مستندات**

`docs/54`: وضعیت را «پیاده‌شده» کن، اعداد واقعی گزارش ساخت فایل و شمار تست‌ها را بنویس، و انحراف پیش‌نمایش (Task 5) را ثبت کن. `docs/05-api.md`: مسیر جدید و پارامتر `source` را اضافه کن. `docs/07-data.md`: `build_mcqa_pharm_db` و `import_mcqa_db` را اضافه کن.

- [ ] **Step 3: بررسی کامل**

Run: `cd backend && EMAIL_CREDENTIALS_FILE="" .venv/bin/python manage.py test apps.quiz apps.lessons apps.progress apps.billing`
Expected: همه PASS.

Run: `cd frontend && npm run typecheck && npm run build:web`
Expected: موفق.

- [ ] **Step 4: بررسی دستی**

- خانه → تایل «آزمون فارماکولوژی» → دسته → موضوع → فصل → ۵ سؤال → پاسخ → نتیجه.
- مونوگراف یک دارو → «خودآزمایی» → اطلاعیهٔ AI → «شروع خودارزیابی» → ۵ سؤال همان دارو.
- برنامهٔ مطالعه → «آزمون کوتاه» → سؤال MedMCQA همان فصل.
- عرض ۳۷۵/۷۶۸/۱۴۴۰ بدون بیرون‌زدگی.

- [ ] **Step 5: کامیت**

```bash
git add -A
git commit -m "docs: record the MedMCQA quiz implementation and drop the old setup"
```
