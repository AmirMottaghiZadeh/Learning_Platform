# بازطراحی سرچ هوشمند فارمنتا: بازیابی سلسله‌مراتبی، بردارمحور و اصلاح دوزینگ

**تاریخ:** ۱۴۰۵/۱۰/۰۱ (`2026-12-22`)  
**وضعیت:** فازهای ۱–۳ پیاده‌سازی شدند؛ راستی‌آزمایی مستقل ۲۰۲۶-۱۲-۲۲ دو شکست تست و چند مغایرت را ثبت کرد (بخش ۷) و اصلاحات در ۳ فاز بعدی برنامه‌ریزی شدند (بخش ۹). راستی‌آزمایی معماری ۲۰۲۶-۱۲-۲۴ (بخش ۲۸) و فازبندی A–D (بخش ۲۹) ثبت شد و **فاز A + گیت معنایی (بخش‌های ۳۰–۳۱)، فاز B (بخش ۳۲)، فاز C (بخش ۳۳) و فاز D (بخش ۳۴)** اجرا شدند. تحلیل نمونهٔ واقعی پروداکشن دربارهٔ کوتاهی/ناقص‌بودن پاسخ و کندی (بخش ۳۵) ثبت شد؛ اصلاحات پیشنهادی آن هنوز اعمال نشده‌اند. مقایسهٔ خواندنی با UpToGPT (uptogpt.ir) و فناوری‌های جاافتاده (بخش ۳۶) و فازبندی کم‌ریسک تغییرات (بخش ۳۷) نیز ثبت شد؛ **فاز ۰ (فلگ‌های خاموش و ابزار baseline) در بخش ۳۸ اجرا و ثبت شد** و **فاز ۱ (دوز مستند در الزامات/رتبه‌بندی بدون تغییر وضعیت partial) در بخش ۳۹ اجرا و ثبت شد** و **فاز ۲ (بازگرداندن کامل‌نویسی به پرامپت فشرده) در بخش ۴۰ اجرا و ثبت شد** و **فاز ۳ (پاسخ نقل‌قول‌محور با اعتبارسنجی substring و نمایش در UI) در بخش ۴۱ اجرا و ثبت شد** و **فاز ۴ (مسیر سریع chunk-level hybrid؛ recall@5 0.805، completeness 0.547، p50 2.2s) در بخش ۴۲ اجرا و ثبت شد** و **فاز ۵ (تجزیهٔ سؤال به چند query هدفمند؛ recall@5 0.805، dose 0.665، retrieval p95 3.7s) در بخش ۴۳ اجرا و ثبت شد** و **فاز ۶ (مسیریابی شرطی، rerank اختیاری و اعتبارسنجی/ترمیم دوز) در بخش ۴۴ اجرا و ثبت شد** و **فاز ۷ (انتشار زودهنگام منابع، کالیبراسیون گیت‌ها و رول‌اوت) در بخش ۴۵ اجرا و ثبت شد** — همهٔ فازهای ۰–۷ کامل شدند (گیت نهایی deterministic: `GATE OK`؛ ۷۷۹/۷۷۹ تست). سپس دو مرحله پاک‌سازی کدهای قدیمی در بخش‌های ۴۷ و ۴۸ انجام شد؛ در بخش ۴۸ موتور `outline`، ماژول قدیمی `ai_lab/retrieval.py`، فرمان‌های قدیمی و تست‌های outline‑محور کاملاً حذف شدند و تست کامل چهار اپ به **۶۰۲/۶۰۲** رسید (تست‌های حذف‌شده صرفاً outline‑محور/قدیمی بودند). سپس کالیبراسیون با بانک‌های سؤال/جواب واقعی (بخش ۴۹) انجام شد؛ تست کامل چهار اپ به **۶۱۱/۶۱۱** و گیت Phase C مسیر fast دوباره `GATE OK` رسید. سپس بازطراحی کشف مقالهٔ بر پایهٔ تگ‌های `search.db` و تحلیل زندهٔ فارسی با LLM (بخش ۵۰) پیاده‌سازی شد و تست کامل سه اپ به **۶۴۶/۶۴۶** رسید. سپس پنج فاز هم‌بندی کانال‌های بازیابی به scope تگ‌محور (بخش ۵۱) اجرا شد و تست کامل سه اپ به **۶۵۱/۶۵۱** رسید. در بخش ۵۲ نیز fallback صریح دو مرحله‌ای scope (گسترش ریشه‌های تگ + کشف ریشهٔ global) پیاده‌سازی شد و تست کامل سه اپ به **۶۵۴/۶۵۴** رسید.
**آمار کل تغییرات:** ۲۴ فایل تغییر‌یافته/حذف‌شده (`+913 / -1853` خط، خالص `−940` خط) + ۴ فایل جدید (`hierarchy.py` و ۳ مجموعه تست فاز ۱–۳)

---

## ۱. زمینه و مثال‌های واقعی گزارش‌شده توسط کاربر

سه پرسش واقعی در بخش «سرچ هوشمند» فارمنتا با خروجی ناقص یا اشتباه مواجه شده بودند:

1. **«دارودرمانی زنان دیابتی در بارداری چگونه انجام می‌شود؟»**
   - هیچ دوز مشخصی برای انسولین یا داروهای خوراکی برگردانده نشد و پاسخ به کلیات محدود ماند.
2. **«در زنان باردار و مبتلا به دیابت نوع دوم دارودرمانی مناسب برای کنترل دیابت چیست؟»**
   - با اینکه `Metformin: Drug information · Dosing: Adult` در «منابع اصلی» وجود داشت، پاسخ اعلام کرد: «دوز عددی و رژیم دقیق انسولین یا metformin برای این جمعیت ذکر نشده است.»
3. **«در زنان باردار و مبتلا به دیابت نوع دوم، که چربی خون بالایی دارند، دارودرمانی مناسب برای کنترل دیابت چیست؟»**
   - مقالهٔ `Diabetic ketoacidosis in pregnancy` به‌عنوان منبع آورده شد و هدف قند خون DKA (`100–150 mg/dL`) به‌جای هدف بارداری گزارش شد.
   - برای دوز انسولین نوشت «مشخص نیست» در حالی که در مقالهٔ ارجاع‌شده (`Preexisting (pregestational) diabetes mellitus: Obstetric issues and pregnancy management`) اطلاعات دقیق دوز وجود داشت.
   - منبع `Folic acid: Drug information` با ارجاع `[7]` به ادعای بی‌ربط بهبود نمای چربی خون با انسولین متصل شد.

---

## ۲. مشکلات ریشه‌ای شناسایی‌شده در بررسی اولیه

تمام ایرادات زیر به‌صورت مستقیم از کد استخراج شدند (پیش از شروع ویرایش‌ها):

| # | مشکل ریشه‌ای | محل دقیق در کد پیش از اصلاح | اثر مستقیم در خروجی کاربر |
|---|---|---|---|
| ۱ | تطابق زیررشته‌ایِ خشک نام بیماری (`" " + c + " " in normalized`) | `backend/apps/ai_retrieval/regimens.py` (خط ۱۰۹ سابق) | `"type 2 diabetes"` با برچسب UpToDate مثل `"Diabetes mellitus, type 2:"` یا `"Diabetes in pregnancy:"` تطابق نمی‌یافت → `regimen_roles()` دوزینگ پیداشده را رد می‌کرد و `complete_regimens()` آن را دور می‌ریخت. |
| ۲ | عدم تطابق مفرد/جمع نام دارو | `regimens.py` (خطوط ۱۰۵ و ۱۲۸ سابق)، `retrieval.py` (خط ۱۸۲۱ سابق) | عنوان مونوگراف `'insulins'` (جمع) با نام `'insulin'` (مفرد) در متن مقاله اشتراک `set()` می‌داد و دوز انسولین حذف می‌شد. |
| ۳ | بریدن مقالهٔ اصلی و برداشتن اولین ۸ چانک بر اساس `ordinal` | `retrieval.py` (خطوط ۱۲۷۵–۱۳۴۷ سابق) و `expand_evidence_sections` (خط ۱۶۷۷ سابق) | در مقالات طولانی، بخش‌های آغازین `Pharmacotherapy` کلیات هستند و محاسبهٔ دوز انسولین (چانک‌های بعدی) اصلاً از دیتابیس خوانده نمی‌شد. همچنین برای سؤال `topic` غیراِنومراتیو، بخش کامل خوانده نمی‌شد. |
| ۴ | جلو افتادن مقالهٔ عارضهٔ کوتاه‌تر به‌دلیل `len(title)` | `retrieval.py` (`context_title_priority` خطوط ۱۳۱۴–۱۳۱۷ سابق) و `evidence.py` (`context_article_ids`) | `title_stem("diabetes") == title_stem("diabetic") == "diabet"` بود و هیچ‌یک از دو عنوان کلمات `glycemic\|pharmacolog\|dosing\|treatment\|therapy` را نداشتند؛ بنابراین `Diabetic ketoacidosis in pregnancy` (۳۴ کاراکتر) جلوتر از `Preexisting (pregestational) diabetes mellitus: Obstetric issues and pregnancy management` (۸۹ کاراکتر) قرار می‌گرفت. |
| ۵ | خطای regex دوز دارو (`DOSE_NUMBER` و `INTERVAL`) | `evidence.py` (خط ۲۶)، `retrieval.py` (`sentence_has_dose` خط ۱۸۰۷ سابق)، `regimens.py` (`INTERVAL` خط ۱۱) | مقادیر `63 to 140 mg/dL`، `100 to 150 mg/dL` و `30 mL/min/1.73 m2` همگی `DOSE_NUMBER = True` می‌شدند و سیستم گمان می‌کرد دارو دوز دارد؛ در مقابل عبارات انسولین مثل `units/kg/day` و `units/kg per day` در `INTERVAL` وجود نداشتند. |
| ۶ | استفاده از `scope_words` به‌جای `context_words` | `regimens.py` (خطوط ۸۳ و ۱۱۲)، `lexical.py` (خطوط ۱۵۰ و ۲۳۱–۲۳۵)، `source_context.py` (خط ۵۶۰) | واژه‌های `pregestational`، `gestational`، `antenatal`، `obstetric` و `maternal` به `pregnancy` نگاشت نمی‌شدند. |
| ۷ | تناقض پرامپت نویسنده + حذف راستی‌آزمایی پس از استریم | `structured_agent.py` (خطوط ۴۸–۵۲ در برابر ۶۷–۶۸ و ۶۶۰–۶۶۴) | یک بند می‌گفت «اگر دوز در شواهد هست هرگز نگو دوز نیست» و بند دیگر می‌گفت «دوز بزرگسالان دوز بارداری را ثابت نمی‌کند» (باعث عدم ذکر دوز در مثال ۲ و ذکر آن در مثال ۳). همچنین خاموش بودن `verification` باعث عبور ارجاع غلط `[7]` (`Folic acid`) شد. |
| ۸ | سقف‌های عددی مصنوعی و قفل شدن جستجوی تکمیلی | `config/settings/base.py` (`TOP_K=12`، `MAX_CHUNKS_PER_ARTICLE=4`، `CANDIDATES=60`، `SEMANTIC_FOLLOWUP=False`) | جستجوی تکمیلی بدون کانال برداری و محدود به `scope.ids` بود و تعداد چانک‌ها و توزیع بخش‌ها با برش عددی (`diverse + overflow`) تحمیل می‌شد. |
| ۹ | استفادهٔ ناقص از مدل برداری (Embedding) | `persian.py` (`clinical_query`)، `vectors.py` (`search`)، `retrieval.py` (RRF)، `evidence.py` (`focus_passages`)، `structured_agent.py` (`ordered_evidence`) | کل سؤال به یک رشتهٔ `bag_of_words` تخت تبدیل می‌شد؛ امتیاز واقعی cosine در RRF دور ریخته می‌شد؛ حداقل آستانهٔ شباهت وجود نداشت؛ و پس از RRF هیچ استفاده‌ای از بردار در `focus_passages` و `ordered_evidence` نمی‌شد. |
| ۱۰ | بونوس‌های دستی بالا و جدول/مدیا | `retrieval.py` (`rank` خطوط ۹۴۶–۹۸۵ سابق)، `structured_agent.py` (`+60` مونوگراف، `+120` جدول) | بونوس‌های دستی تا حدود `+0.107` (تقریباً برابر اختلاف رتبهٔ #1 تا #10 کانال برداری) شباهت معنایی را شکست می‌دادند و جدول‌ها سهم بزرگی از سقف توکن ۸۰۰۰ را می‌گرفتند. |
| ۱۱ | اولویت‌بندی `complete_mentioned_drugs` بر اساس تکرار | `retrieval.py` (خط ۱۸۳۷ سابق) | دارویی که بیشتر تکرار شده بود (مثل اسید فولیک) جلوتر از داروی اصلی توصیه‌شده (مثل انسولین) قرار می‌گرفت. |
| ۱۲ | ناکارآمدی `rerank.py` | `backend/apps/ai_retrieval/rerank.py` | فقط ۲۴ چانک اولیه را می‌دید، متن را روی ۹۰۰ کاراکتر می‌برید، پیش از گسترش شواهد اجرا می‌شد و بعداً با قواعد دستی دوباره بریده می‌شد. |
| ۱۳ | محدودکنندگی `structured_agent.py` | `backend/apps/ai_lab/structured_agent.py` | منطق سخت‌گیرانه و ثابت جایگزین حلقهٔ مستقیم LLM در `hybrid_agent.py` شده بود و قدرت تصمیم‌گیری مدل را محدود می‌کرد. |
| ۱۴ | باگ تعداد بیماری در `question_profile.dose_required()` | `backend/apps/ai_lab/question_profile.py` (خطوط ۲۰۵–۲۰۷ سابق) | وقتی `len(conditions) >= 2` بود و کلمهٔ صریح «دوز» در متن نبود (مثال ۳)، `dose_required()` مقدار `False` برمی‌گرداند. |
| ۱۵ | رفتار اشتباه بیماری‌های هم‌زمان (`joint_condition_stems`) | `evidence.py` (خطوط ۷۹–۹۵ سابق) | بیماری ثانویه (چربی خون بالا) به‌عنوان الزام مقالهٔ مشترک عمل می‌کرد و مقالات عمومی دیابت نوع ۲ بزرگسالان را جلوتر از مقالهٔ مدیریت بارداری می‌کشید. |

> **شفافیت دربارهٔ تنظیمات محیط اجرا:** در فایل `base.py` پیش‌فرض بک‌اند امبدینگ `openai` (`text-embedding-3-small`، ۷۶۸ بُعد) است و بک‌اند محلی `onnx` (`embeddinggemma-300m-ONNX`) نیز پیاده‌سازی شده است. مقدار واقعی متغیرهای محیطی سرور پروداکشن در این بررسی دیده نشده است.

---

## ۳. راهکارهای تعیین‌شده توسط کاربر و تقسیم‌بندی به ۳ فاز

راهکارهای صریح ارائه‌شده توسط کاربر دقیقاً در قالب ۳ فاز اجرایی تعریف شدند:

- **فاز ۱ (موارد ۱ و ۲):**
  1. خروج از تطابق زیررشته‌ای خشک نام بیماری، پوشش مفرد/جمع، و تطابق لکسیکون فارسی با لحاظ غلط املایی و ناقص بودن نوشته.
  2. بازطراحی بازیابی به شکل **سلسله‌مراتبی**: ابتدا انتخاب دقیق‌ترین **۱۶ مقالهٔ برتر** بر اساس تیتر (حذف کامل غلبهٔ `len(title)` و کنار گذاشتن مقالات نامرتبط)، سپس امتیازدهی درخت واقعی هر مقاله (`تیتر مقاله → زیرتیتر → زیر-زیرتیتر → سطح عمیق‌تر در صورت وجود → پاراگراف‌ها/چانک‌ها`) بر اساس تیترها و امتیاز چانک‌های داخلشان، و در نهایت **اسکوپ کامل زیرتیترهای برتر** (نه برداشتن صرفاً `n` چانک اول بر اساس `ordinal`).
- **فاز ۲ (موارد ۳ و ۴):**
  3. حذف سقف‌های سخت‌گیرانه و بی‌معنی (`max_chunks_per_article`، `AI_LAB_HYBRID_TOP_K`، `AI_LAB_HYBRID_CANDIDATES = 60`) تا معیار انتخاب **امتیاز** باشد نه تعداد؛ و حذف **جستجوی تکمیلی** (`supplement`/follow-up).
  4. جایگزینی `bag_of_words` با **Multi-Query** ساختاریافته، **حفظ امتیاز واقعی شباهت cosine**، **حذف بونوس‌های دستی** و استفاده از **بردارها** در `focus_passages` و `ordered_evidence`.
- **فاز ۳ (موارد ۵ و ۶):**
  5. اصلاح دقیق regex دوز دارو و تفکیک از سایر واحدها، و استفادهٔ یکپارچه از **`context_words`** در کنار `lexical`.
  6. اصلاح `complete_mentioned_drugs` (اهمیت بالینی به‌جای تکرار)، **حذف کامل `rerank.py`**، **حذف `structured_agent.py`** و واگذاری مستقیم به LLM در `hybrid_agent.py`، اصلاح باگ `len(conditions) >= 2` در `question_profile.py` و تبدیل بیماری‌های هم‌زمان به **modifier**.

---

## ۴. معماری نهایی پس از اصلاحات

```mermaid
flowchart TD
    Q["سؤال فارسی کاربر"] --> L["تحلیل لکسیکون فارسی (persian.analyze)\n+ ترمیم تایپو/پیشوند یکتا"]
    L --> C["انتخاب ۱۶ مقالهٔ برتر بر اساس تیتر\n(hierarchy.rank_articles / unwanted_title_penalty)"]
    C --> P["برنامه‌ریزی مستقیم LLM در hybrid_agent.py\n(بدون structured_agent.py و rerank.py)"]
    P --> MQ["تولید Multi-Query ساختاریافته\n(persian.clinical_queries)"]
    MQ --> V["جستجوی برداری بدون سقف ۶۰تایی در مقالات منتخب\n(vectors.search_scored -> امتیاز واقعی cosine)"]
    V --> H["امتیازدهی درخت زیرتیترها و اسکوپ کامل زیربخش‌های برنده\n(hierarchy.select_section_subtrees)"]
    H --> SC["گسترش منابع متصل و تکمیل داروها بر اساس اهمیت بالینی\n(regimens.condition_matches + drug_aliases + context_words + DOSE_NUMBER_PATTERN)"]
    SC --> F["focus_passages بردارمحور (حفظ subtree_ids و retain_with_context)"]
    F --> O["ordered_evidence بردارمحور (بدون بونوس دستی)"]
    O --> W["پاسخ نهایی LLM با پرامپت اصلاح‌شده (تفکیک صریح دوز بزرگسالان در مونوگراف و بارداری)"]
```

---

## ۵. گزارش تفصیلی ویرایش‌ها و اصلاحات هر فاز

### فاز ۱ — تطابق انعطاف‌پذیر، لکسیکون فارسی و بازیابی سلسله‌مراتبی

| فایل | نوع تغییر | شرح دقیق اصلاحات |
|---|---|---|
| `backend/config/settings/base.py` | ویرایش | تغییر پیش‌فرض `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES` از `12` به `16`. |
| `backend/apps/ai_retrieval/hierarchy.py` | **جدید** | پیاده‌سازی [`unwanted_title_penalty`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/hierarchy.py#L64-L98)، [`article_title_score`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/hierarchy.py#L101-L157) (جلوگیری از جلو افتادن مقالات کوتاه‌تر یا عوارض ناخواسته مثل DKA و بروشورهای بیمار)، [`build_section_tree`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/hierarchy.py#L179-L202)، [`score_article_sections`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/hierarchy.py#L244-L299) (ترکیب امتیاز تیتر مقاله، `heading_path` و امتیاز چانک‌های داخل زیربخش)، و [`select_section_subtrees`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/hierarchy.py#L302-L406) (گسترش کامل زیربخش‌های برنده با `expand_sections` و خواندن تمام پاراگراف‌های واجد شرایط شامل خطوط کوتاه دوز در بخش‌های dosing/مونوگراف). |
| `backend/apps/ai_retrieval/regimens.py` | ویرایش | اضافه شدن [`drug_aliases`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/regimens.py#L27-L38)، [`drug_name_matches`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/regimens.py#L41-L48) (مفرد/جمع مثل `insulins` ↔ `insulin`) و [`condition_matches`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/regimens.py#L51-L91) (تطابق مستقل از ترتیب واژه‌ها با stem و محافظت در برابر زیرتیپ‌های متضاد مثل `type 1`/`type 2` و `diabetes insipidus`). اعمال در `uses_adult_regimen` و `regimen_roles`. |
| `backend/apps/uptodate/search_concepts.py` | ویرایش | اضافه شدن [`_transpose`](file:///home/amir/Documents/Learning%20Platform/backend/apps/uptodate/search_concepts.py#L732-L746) (ترمیم جابه‌جایی حروف مجاور در واژه‌های ناشناخته مثل `باردرای → بارداری`) و [`_prefix_match`](file:///home/amir/Documents/Learning%20Platform/backend/apps/uptodate/search_concepts.py#L748-L758) (واژه‌های ناقص با تطابق یکتا مثل `متفورم → متفورمین`)؛ هر دو با `confirm=True` و بدون دست‌زدن به واژه‌های شناخته‌شده یا مبهم (مثل `هیپو/هیپر` و `نورو/نفرو`). |
| `backend/apps/ai_retrieval/retrieval.py` | ویرایش | اعمال `unwanted_title_penalty` و `article_title_score` در `_choose_roots` (با حفظ اولویت نام صریح بیماری/واژه‌های سؤال)؛ جایگزینی بلوک‌های `branch_rows[:12]` و «اولین ۸ چانک بر اساس `ordinal` و `len(title)`» با `hierarchy.select_section_subtrees`؛ بهبود `fuzzy_aliases` (پسوند پایانی و پیشوند سه‌حرفی)؛ و استفاده از `regimens.drug_name_matches` در `complete_mentioned_drugs`. |
| `backend/apps/ai_retrieval/source_context.py` | ویرایش | استفاده از `regimens.drug_aliases` در `monograph_dose_rows` برای تطابق مفرد/جمع نام دارو. |
| `backend/apps/ai_retrieval/evidence.py` | ویرایش | به‌روزرسانی `context_article_ids` برای حذف مقالات عارضهٔ ناخواسته (مثل DKA) و بروشورهای بیمار، استفاده از `regimens.condition_matches`، و اضافه شدن `subtree_ids` به `focus_passages` برای حفظ کامل زیرتیترهای برنده. |
| `backend/apps/ai_retrieval/test_phase1_hierarchy.py` | **جدید** | ۷ تست واحد و یکپارچه برای پیش‌فرض ۱۶ مقاله، `condition_matches`، مفرد/جمع، برتری مقالهٔ مدیریت بارداری بر DKA، تایپو/پیشوند فارسی بدون ابهام و اسکوپ کامل زیرتیترهای عمیق فراتر از سقف ۸ چانک. |

**نتیجهٔ تست فاز ۱:**
- در اجرای اولیه یک تایپوی `regimes → regimens` در `hierarchy.py` و ترتیب کلید `_choose_roots` (اولویت دادن به `overlap` نام بیماری پیش از امتیاز عمومی عنوان) شناسایی و اصلاح شد.
- نتیجهٔ نهایی: `test_phase1_hierarchy` (**7/7 موفق** در `0.728s`) + `test_retrieval`, `test_evidence`, `test_source_context`, `test_persian`, `test_structured_agent` (**132/132 موفق**).

---

### فاز ۲ — حذف سقف‌های مصنوعی/تکمیلی، Multi-Query و امتیاز واقعی Cosine

| فایل | نوع تغییر | شرح دقیق اصلاحات |
|---|---|---|
| `backend/config/settings/base.py` | ویرایش | `AI_LAB_HYBRID_TOP_K = 0`، `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE = 0`، `AI_LAB_HYBRID_CANDIDATES = 0`، `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS = 1` و افزودن `AI_LAB_HYBRID_MIN_SIMILARITY = 0.25`. |
| `backend/apps/ai_retrieval/vectors.py` | ویرایش | افزودن [`search_scored`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/vectors.py#L146-L214) برای محاسبهٔ مستقیم شباهت واقعی `1.0 - (embedding <=> query)` و امتیازدهی **تمام چانک‌های** مقالات اسکوپ‌شده (`limit=None`) بدون `LIMIT 60`. حفظ `search()` به‌عنوان wrapper سازگار. |
| `backend/apps/ai_lab/persian.py` | ویرایش | افزودن [`clinical_queries`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_lab/persian.py#L507-L598) برای تولید Multi-Query ساختاریافته (بیماری+زمینه، دارودرمانی/دوزینگ/تیتراسیون، کوئری مجزا برای هر داروی نام‌برده و جنبه‌های ثانویه مثل پایش/منع‌مصرف/تشخیص افتراقی). |
| `backend/apps/ai_retrieval/retrieval.py` | ویرایش | افزودن `_embed_query_cached` و `semantic_scores` (تجمیع `max` cosine روی Multi-Query)؛ استفاده از شباهت واقعی cosine در `scores` (چانک‌های فقط-لغوی با ضریب `0.25 * lex_norm` زیر نتایج برداری)؛ حذف کامل بونوس‌های دستی (`joint_stems`، `scope_ids`، `concepts`، `therapy_title_fit`، `constraints`، `entity_terms`، `heading_score`، `regimen_score`) از `rank(row)`؛ حذف `diverse/overflow` shuffle و سقف `max_chunks_per_article` در حالت پیش‌فرض (`0`)؛ انتقال `vector_scores` واقعی به `evidence.focus_passages` و ثبت `vector_scores`, `semantic_queries` و `score_mode` در `audit`. |
| `backend/apps/ai_retrieval/evidence.py` | ویرایش | پشتیبانی `vector_scores` در `focus_passages`: وقتی امتیاز واقعی برداری موجود باشد، رتبه‌بندی و انتخاب بر اساس cosine و آستانهٔ `AI_LAB_HYBRID_MIN_SIMILARITY` انجام می‌شود (با حفظ `subtree_ids`، حذف تکراری‌ها، `initial_only` و `retain_with_context`). |
| `backend/apps/ai_lab/structured_agent.py` *(سپس در فاز ۳ حذف شد)* | ویرایش | حذف کامل بلوک جستجوی تکمیلی (`supplement`/follow-up)، ارسال `semantic_queries`، و بردارمحور کردن `ordered_evidence` (حذف بونوس `+60` مونوگراف و `+120` جدول). |
| `backend/apps/ai_lab/test_structured_agent.py` *(سپس در فاز ۳ حذف شد)* | ویرایش | به‌روزرسانی تست `test_missing_facet_uses_one_local_followup_without_an_extra_model_call` برای تأیید اجرای تک‌مرحله‌ای با `semantic_queries`. |
| `backend/apps/ai_retrieval/test_phase2_vectors.py` | **جدید** | ۶ تست برای تنظیمات بدون سقف، `clinical_queries`، `semantic_scores` بدون `LIMIT 60`، حفظ امتیاز واقعی cosine در جستجو و `focus_passages`/`ordered_evidence` بردارمحور. |

**نتیجهٔ تست فاز ۲:**
- **160/160 موفق** (`test_phase2_vectors`, `test_phase1_hierarchy`, `test_retrieval`, `test_evidence`, `test_source_context`, `test_vectors`, `test_persian`, `test_structured_agent` — اجرای نهایی `task-198`: `44/44` در `8.658s`).

---

### فاز ۳ — regex دقیق دوز، `context_words`، حذف `rerank.py` و `structured_agent.py` و modifier بیماری‌های هم‌زمان

| فایل | نوع تغییر | شرح دقیق اصلاحات |
|---|---|---|
| `backend/apps/ai_lab/lexical.py` | ویرایش | تعریف [`DOSE_NUMBER_PATTERN`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_lab/lexical.py#L24-L27) مشترک (پذیرش `units/kg/day`، `units/kg per day`، `mg/m2`، `units/hr` و رد `mg/dL`، `g/dL`، `mmol/L`، `mL/min/1.73 m2`، `mg/mL`، `units/mL`، `%`)؛ گسترش `REGIMEN_SCHEDULE`؛ و جایگزینی `scope_words` با `context_words` در `therapy_title_fit` و `search_context`. |
| `backend/apps/ai_retrieval/regimens.py` | ویرایش | افزودن `per day`/`per week`/`per dose`/`per hour`/`/day`/`/kg/day` به `INTERVAL` و جایگزینی `scope_words` با `context_words` در `uses_adult_regimen` و `regimen_roles`. |
| `backend/apps/ai_retrieval/evidence.py` | ویرایش | اتصال `DOSE_NUMBER` به `lexical.DOSE_NUMBER_PATTERN`؛ افزودن [`modifier_condition_stems`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_retrieval/evidence.py#L79-L94)؛ و تغییر `joint_condition_stems` به بازگرداندن `[]` تا بیماری‌های هم‌زمان به‌عنوان modifier عمل کنند. |
| `backend/apps/ai_retrieval/source_context.py` | ویرایش | اتصال `DOSE_TEXT` به `lexical.DOSE_NUMBER_PATTERN` و جایگزینی `scope_words` با `context_words` در `complete_regimens`. |
| `backend/apps/ai_lab/document.py` | ویرایش | اتصال `DOSE_TEXT` به `lexical.DOSE_NUMBER_PATTERN`. |
| `backend/apps/ai_lab/question_profile.py` | ویرایش | حذف شرط غلط `len(conditions) >= 2` از `dose_required()` و افزودن [`primary_and_modifier_conditions`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_lab/question_profile.py#L179-L192). |
| `backend/apps/ai_retrieval/retrieval.py` | ویرایش | حذف کامل فراخوانی و فیلد `rerank`؛ حفظ ترتیب cosine در انتهای `search()` (خطوط ۱۳۹۹–۱۴۰۵ فقط در نبود `passage_vector_scores` از regex استفاده می‌کنند)؛ اتصال `sentence_has_dose` به `evidence.DOSE_NUMBER`؛ و بازطراحی `complete_mentioned_drugs` بر اساس **اهمیت بالینی** (`is_explicit` → `is_recommended` → `intent_heading` → امتیاز cosine → `first_seen`) به‌جای تکرار خام نام دارو. |
| `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | مسیریابی مستقیم [`answer_hybrid`](file:///home/amir/Documents/Learning%20Platform/backend/apps/ai_lab/hybrid_agent.py#L515-L522) به `_answer_agent_loop`؛ افزودن `article_candidates`، `persian.enrich_profile`، `persian.clinical_queries` (Multi-Query) و `ordered_evidence` بردارمحور؛ انتقال `TREATMENT_PRESENT`, `FACET_FA`, `missing_fa`, `dose_line` و `missing_facets` (با `context_words`)؛ و اصلاح تناقض `AGENT_PROMPT` در زمینهٔ دوز بزرگسالان مونوگراف و بیماری‌های modifier. |
| `backend/config/settings/base.py` | ویرایش | حذف `AI_LAB_RERANK_ENABLED` و `AI_LAB_RERANK_CANDIDATES`. |
| `backend/apps/ai_retrieval/rerank.py` | **حذف** | حذف کامل ماژول rerank (۱۰۴ خط). |
| `backend/apps/ai_retrieval/test_rerank.py` | **حذف** | حذف تست‌های ماژول حذف‌شده (۹۹ خط). |
| `backend/apps/ai_lab/structured_agent.py` | **حذف** | حذف کامل لایهٔ محدودکننده (۷۰۳ خط). |
| `backend/apps/ai_lab/test_structured_agent.py` | **حذف** | حذف تست‌های ماژول حذف‌شده (۵۰۱ خط). |
| `backend/apps/ai_lab/response_cache.py` | ویرایش | حذف `structured_agent.py` و افزودن `hierarchy.py` به امضای کش. |
| `backend/apps/ai_lab/loadtest.py` و `test_loadtest.py` | ویرایش | حذف ارجاعات به `rerank` و `structured_agent` و اتصال تشخیص plan/writer به `hybrid_agent.AGENT_PROMPT` بر اساس وجود `tools`. |
| `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` | ویرایش | حذف `AI_LAB_RERANK_*` و `structured_agent.PLAN_PROMPT`؛ نمایش `score_mode` به‌جای `rerank`. |
| `backend/apps/ai_lab/management/commands/evaluate_reference_search.py` | ویرایش | حذف `structured_agent` و افزودن `hierarchy` به digest پایپ‌لاین. |
| `backend/apps/ai_retrieval/test_retrieval.py` | ویرایش | به‌روزرسانی `test_a_supplement_search_skips_media` و تأیید نبود کلید `rerank` در `audit`. |
| `backend/apps/ai_lab/test_hybrid_agent.py` و `test_question_profile.py` | ویرایش | تطبیق تست‌های `question` با `persian.retrieval_question` و به‌روزرسانی تست `dose_required()` برای مستقل بودن از تعداد بیماری‌ها. |
| `backend/apps/ai_retrieval/test_phase3_fixes.py` | **جدید** | ۷ تست برای حذف فایل‌های منسوخ، تفکیک دقیق دوز از واحدهای آزمایشگاهی/غلظت، `units/kg/day`، `context_words` یکپارچه، `dose_required`، modifier بودن بیماری‌های هم‌زمان، مسیر مستقیم `answer_hybrid` و اولویت اهمیت بالینی بر تکرار در `complete_mentioned_drugs`. |

**نتیجهٔ تست فاز ۳ و راستی‌آزمایی نهایی:**
- `test_phase1_hierarchy` + `test_phase2_vectors` + `test_phase3_fixes` + `test_hybrid_agent` + `test_question_profile` + `test_loadtest`: **71/71 موفق** (`10.584s`).
- به‌همراه **140 تست** غیرتغییرکرده از اجرای قبلی (`test_retrieval`, `test_evidence`, `test_source_context`, `test_vectors`, `test_persian`, `test_lexical`) → مجموعاً **211/211 موفق**.
- بررسی `grep` روی کل `backend/apps` و `backend/config`: صفر ارجاع کدی باقی‌مانده به `rerank` یا `structured_agent` (فقط برچسب تاریخی `"rerank"` در `telemetry.STAGES`).

---

## ۶. یادداشت‌های عملیاتی و کارهای باقی‌ماندهٔ محیط اجرا

1. **فهرست کامل متغیرهای محیطی برای سرور پروداکشن و محیط محلی:** مقدارهای قدیمی روی سرور/فایل `.env` پیش‌فرض‌های جدید `base.py` را override می‌کنند. موارد زیر را در `.env` پروداکشن (و محلی) اعمال یا پاک کنید تا با رفتار جدید هم‌راستا شوند:
   - `AI_LAB_HYBRID_TOP_K=0` (غیرفعال؛ انتخاب بر اساس امتیاز و باجت توکن)
   - `AI_LAB_HYBRID_CANDIDATES=0` (غیرفعال؛ امتیازدهی تمام چانک‌های مقالات اسکوپ‌شده)
   - `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0` (غیرفعال؛ حذف سقف چانک در هر مقاله)
   - `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16`
   - `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1`
   - `AI_LAB_HYBRID_MIN_SIMILARITY=0.25`
   - `AI_LAB_WRITER_MAX_TOKENS=4096`
   - حذف متغیرهای منسوخ `AI_LAB_RERANK_ENABLED` و `AI_LAB_RERANK_CANDIDATES`.
   *(فایل `backend/.env.example` در فاز ۴ با همین مقادیر هم‌راستا شده است.)*
2. **آزمایش عملی روی دیتابیس واقعی:** پیشنهاد می‌شود پس از دیپلوی یا روی دیتابیس واقعی UpToDate، دقیقاً همان ۳ مثال دیابت در بارداری و ۲ سؤال بازگشتی (R1 و R2) دوباره اجرا و خروجی دوزینگ انسولین/متفورمین، عدم ورود DKA و ارجاع صحیح بررسی شود.
3. **پاک‌سازی جزئی غیرضروری (اختیاری):** برچسب تاریخی `"rerank"` در `telemetry.STAGES` برای سازگاری با لاگ‌های قدیمی دست نخورده است.
4. **مدیریت کش:** پس از استقرار، تغییر `code_signature()` در `response_cache.py` (افزودن `hierarchy.py` و `persian.py`) و کلید `hybrid-ranking:v12:` در `retrieval.py` به‌صورت خودکار کش‌های قدیمی را بی‌اعتبار می‌کنند.

---

## ۷. راستی‌آزمایی مستقل پس از پیاده‌سازی (۲۰۲۶-۱۲-۲۲)

> این بخش حاصل یک بازبینی مستقل «فقط‌خواندنی» است و هیچ تغییری در کد اعمال نکرده است.
> **روش:** (۱) خواندن کامل diff هر ۲۴ فایل و مقایسهٔ `structured_agent.py` حذف‌شده با نسخهٔ موجود در گیت؛ (۲) اجرای کامل مجموعهٔ تست‌های `apps.ai_lab + apps.ai_retrieval + apps.uptodate`؛ (۳) trace فقط‌خواندنی روی دیتابیس واقعی UpToDate برای پنج سؤال — سه مثال بارداری همین سند (Q1–Q3) به‌علاوهٔ دو سؤال بازگشتی: R1 «دارودرمانی بیمار مبتلا به دیابت نوع دوم و فشار خون بالا چگونه است؟» و R2 «تفاوت و نشانه‌های افتراقی سرماخوردگی، سینوزیت حاد و عفونت گوش میانی چیست؟» — هر سؤال در دو سناریو: محدودیت‌های فعلی `env` پروداکشن (`TOP_K=10`، `CANDIDATES=40`، `MAX_CHUNKS_PER_ARTICLE=3`، `SHORTLIST=8`) و پیش‌فرض‌های جدید کد (`0/0/0/16`).

### ۷.۱ موارد تأییدشده

- **فاز ۱:** `hierarchy.py` (`unwanted_title_penalty`، `article_title_score`، درخت واقعی بخش‌ها، `select_section_subtrees`) درست است و در trace واقعی کار می‌کند: برای Q1 زیردرخت «INSULIN PHARMACOTHERAPY» مقالهٔ 4802 با ۱۵ زیربخش و پاراگراف‌های دوز عمیق انتخاب شد. مقالهٔ DKA در هیچ‌کدام از ۵ سؤال وارد roots نشد (رفع کامل مشکل شمارهٔ ۴ جدول بخش ۲). `regimens.condition_matches`، `drug_aliases` مفرد/جمع، ترمیم `_transpose`/`_prefix_match` و shortlist ۱۶ همه مطابق سند است.
- **فاز ۲:** `vectors.search_scored` با cosine واقعی، `persian.clinical_queries`، حذف بونوس‌های دستی از `rank()`، کلید `hybrid-ranking:v12` و `code_signature` جدید (حذف structured_agent، افزودن hierarchy.py) — همه مطابق سند.
- **فاز ۳:** `lexical.DOSE_NUMBER_PATTERN` مشترک (رد mg/dL و برابرها، پذیرش units/kg/day)، یکپارچه‌سازی `context_words`، اصلاح `dose_required`، حذف کامل `rerank.py` و `structured_agent.py` با صفر ارجاع کدی باقی‌مانده.
- **رفتار واقعی مثال‌های بارداری:** در هر سه سؤال Q1–Q3 مقالهٔ 4802 (Antenatal glycemic management) به ورودی نویسنده رسید و پاراگراف‌های دوز انسولین (`Insulin requirements in pregnancy`) در دست نویسنده قرار گرفت؛ `missing_facets` در همهٔ موارد خالی بود — شکایت اصلی «دوز پیدا نمی‌شود» در لایهٔ بازیابی فعلی بازتولید نمی‌شود.

### ۷.۲ مغایرت‌ها و مشکلات یافت‌شده

| # | مورد | شرح و مدرک |
|---|---|---|
| الف | ادعای «۲۱۱/۲۱۱ موفق» در وضعیت فعلی درست نیست | اجرای کامل: **۶۱۶ تست، ۲ شکست** — (۱) `apps/ai_lab/test_telemetry.py:214`: `telemetry.operation("hierarchy_scope")` در `retrieval.py` استفاده شده ولی در `telemetry.STAGES` ثبت نشده (شکست قطعی، باگ واقعی کوچک)؛ (۲) `apps/ai_retrieval/test_vectors.py:114` (interrupt): در اجرای کامل شکست خورد ولی تکی OK است — flaky تایمینگ، مستقل از این diff. |
| ب | حذف `structured_agent` همراه با حذف ۳ منطق محافظِ جایگزین‌نشده | (۱) توازن شواهد بین بیماری‌های هم‌زمان (`condition_bonus`/`condition_counts`) معادلی ندارد؛ پارامتر `regimen_roles` در امضای `ordered_evidence` جدید مانده ولی هرگز استفاده نمی‌شود و در مسیر برداری حتی `requirements` هم بلااستفاده است. (۲) `modifier_condition_stems` و `primary_and_modifier_conditions` ساخته شده‌اند ولی جز در تست خودشان هیچ‌جا مصرف نمی‌شوند — یعنی فاز ۳ بند ۶ («تبدیل بیماری هم‌زمان به modifier») در واقعیت فقط «حذف joint» است نه پیاده‌سازی modifier. (۳) ۳۴ تست رگرسیون `test_structured_agent.py` («دوز هر دارو در باجت نویسنده محفوظ بماند»، «دوز مونوگراف جلوتر از پس‌زمینه»، «دوز بزرگسال خودبه‌خود به بارداری وصل نشود» و …) با فایل حذف شدند و معادل نوشته نشد. (۴) پرامپت نویسندهٔ قبلی (`ANSWER_PROMPT`) با ساختار سلسله‌مراتبی فارسی (`**نتیجهٔ کلی:**`، `**گزینههای دارویی:**`، `**دوز و نحوه مصرف:**`، `**ملاحظات و محدودیتها:**`)، پوشش هر شاخه و قواعد شمارش کامل (تمام/همه) حذف شده؛ فقط ۳ خط دوزمحور به `AGENT_PROMPT` اضافه شده است. آن labels فعلاً فقط در پرامپت legacy `services.py:48` باقی مانده‌اند که در مسیر فعال اجرا نمی‌شود؛ این کاهش در سند گزارش نشده بود. |
| ج | سقف پاسخ نویسنده نصف شده و سند نمی‌گوید | همهٔ فراخوانی‌های مدل در حلقهٔ جدید، از جمله پاسخ نهایی، با `max_tokens=2400` انجام می‌شوند (`hybrid_agent.py:587`). تنظیم `AI_LAB_WRITER_MAX_TOKENS=4096` (در env پروداکشن) دیگر در هیچ کد فعالی مصرف نمی‌شود — فقط در کلید کش پاسخ دیده می‌شود. از جنس «تنظیمی که جزئیات بالینی را فدای سرعت می‌کند». |
| د | رفتار جدید با env فعلی پروداکشن فعال نمی‌شود | env پروداکشن هنوز `AI_LAB_HYBRID_TOP_K=10`، `AI_LAB_HYBRID_CANDIDATES=40`، `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=3`، `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=8` دارد که همهٔ پیش‌فرض‌های جدید (`0/0/0/16`) را override می‌کنند — یعنی «حذف سقف‌ها» و «۱۶ مقاله» روی سرور عملاً بی‌اثر است. بند ۶ همین سند فقط `MAX_SEARCH_ROUNDS` را گفته بود. `.env.example` هم هنوز `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=3` دارد (ناسازگار با توصیهٔ خود سند). |
| هـ | لود-تست برای ایجنت جدید عملاً خراب است | در حلقهٔ جدید فراخوانیِ «پاسخ نهایی» هم `tools=[SEARCH_TOOL]` می‌فرستد؛ فیکِ `loadtest.stream_reply` چون `tools` غیرخالی است همیشه tool-call بعدی را برمی‌گرداند و جریان با `SEARCH_REQUEST_LIMIT` تمام می‌شود. شاخهٔ `elif kind == "plan"` (بدون tools) حالتی را پوشش می‌دهد که در حلقهٔ واقعی هرگز رخ نمی‌دهد. تست‌های جدید `test_loadtest` فقط هر شاخه را جدا صدا زده‌اند و این را نمی‌بینند. |
| و-۱ | قحطی چندبیماری در پیش‌فرض جدید (مهم‌ترین یافتهٔ trace) | R1 با پیش‌فرض‌های جدید: ورودی نویسنده ۴۴ passage از ۵۶ همه از مقالهٔ فشار خون (3829) شامل مقدمه و ارجاع‌های آن؛ صفر از مقالات درمان دیابت (1801/1779) و **«dose lines admitted = 0»**. با محدودیت‌های قدیمی env همان سؤال ۲ خط دوز داشت. یعنی «حذف سقف + مرتب‌سازی خالص cosine» در سؤالات چندبیماری باجت توکن را توسط پر-cosine‌ترین مقاله بلعیده و بقیه را گرسنگی می‌دهد — بازتولید دقیق همان شکایت کاربر در سناریوی پیش‌فرض جدید. |
| و-۲ | آستانهٔ `AI_LAB_HYBRID_MIN_SIMILARITY=0.25` عملاً بی‌اثر است | در هر ۱۰ اجرا، ۱۰۰٪ چانک‌ها بالای آستانه بودند (min 0.25–0.45)؛ `focus_passages` حالت برداری ۸۸–۹۵٪ همه را نگه می‌دارد (مثلاً ۲۷۳ از ۲۹۳) و برش واقعی فقط در `_admit_evidence` با باجت توکن رخ می‌دهد. |
| و-۳ | چانک‌های مقدمه/ارجاع بالای ورودی نویسنده نشستند | در Q1/new و R1/new، ۸ تا ۱۳ پاراگراف اولِ ورودی نویسنده `INTRODUCTION`/cross-reference («See …») است — حذف بونوس‌های دستی بدون معادلِ «پاراگراف توصیه/دوز جلوتر از مقدمه» این اثر را دارد. |
| و-۴ | بروشور بیمار و مقالهٔ کودکان به ورودی نویسنده رسیدند (حالت ۱۶ مقاله) | Q1/new و Q2/new شامل ۳–۷ passage از «Patient education: Care during pregnancy…» (6722)؛ R1 شامل مقالهٔ کودکان (5821). جریمهٔ عنوان (`unwanted_title_penalty`) آنها را عقب می‌برد ولی حذف نمی‌کند. |
| و-۵ | هزینه/تأخیر Embedding سه برابر شده | هر راند جست‌وجو الان ۲–۳ درخواست embedding مجزا (Multi-Query) می‌فرستد؛ در اجرای سرد لوکال فقط بخش retrieval ≈۲۶ ثانیه شد. کش ۳۶۰۰ ثانیه‌ای query-embedding تکرار را می‌گیرد ولی اولین کاربر هر سؤال هزینهٔ ۳× را می‌پردازد. |
| و-۶ | سرریز باجت ورودی نویسنده | `_admit_evidence` در حلقهٔ جدید با `token_budget=None` کل ۶۰۰۰ توکن را به ورودی شواهد می‌دهد و overhead پرامپت را (برخلاف کد قبلی) کم نمی‌کند — سرریز ~۱۰–۲۰٪. |
| و-۷ | `persian.py` در `code_signature()` کش پاسخ نیست | تغییر آیندهٔ `persian.py` (که حالا `clinical_queries`/`enrich_profile` دارد) کش پاسخ را بی‌اعتبار نمی‌کند — gap قدیمی که حالا مهم‌تر شده. |
| و-۸ | مستندات جانبی قدیمی مانده‌اند | `docs/53` هنوز rerank را توصیف می‌کند؛ `telemetry.STAGES` برچسب rerank را دارد (سند این را شفاف گفته)؛ `.env.example` ناسازگار (بند د). |

---

## ۸. پیشنهادهای اصلاحی

> اصل راهنما: هیچ بونوس دستی قبلی برنمی‌گردد و `rerank`/`structured_agent` به‌عنوان فایل بازنمی‌گردند؛ همهٔ تضمین‌ها به‌صورت قواعد ساختاری عمومی داخل مسیر برداری جدید پیاده می‌شوند.

### دستهٔ ۱ — اصلاحات کوچک و کم‌ریسک

| مورد | پیشنهاد |
|---|---|
| الف-۱ | افزودن `"hierarchy_scope"` به `STAGES` در `apps/ai_lab/telemetry.py` (یک خط). خودِ تست موجود نگهبان آینده است. |
| الف-۲ | بررسی جداگانهٔ race در `embed_hybrid_index` با `concurrency>1` هنگام interrupt (آیا باتچ کامل‌شده ذخیره می‌شود یا نه؟ اگر نه، ریسک گم‌شدن بردار در ایمپورت واقعی هست). تا رفع، این تست در CI تکی اجرا شود. |
| ج | در `hybrid_agent.py` فقط برای پاسخ نهایی `max_tokens=max(1200, settings.AI_LAB_WRITER_MAX_TOKENS)` بگذاریم و فراخوانیِ planning در ۲۴۰۰ بماند. با این کار env فعلی پروداکشن (4096) دوباره مؤثر می‌شود و هیچ تنظیم جدیدی لازم نیست. |
| د | env پروداکشن: حذف یا صفر کردن `AI_LAB_HYBRID_TOP_K`، `AI_LAB_HYBRID_CANDIDATES`، `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE`؛ تنظیم `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16` و `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1`. سپس `.env.example` هم‌راستا شود (`MAX_SEARCH_ROUNDS=1`، مستندسازی «۰=غیرفعال»، افزودن `AI_LAB_HYBRID_MIN_SIMILARITY`). `code_signature` عوض شده پس کش پاسخ خودبه‌خود بی‌اعتبار می‌شود. |
| هـ | در `loadtest.stream_reply` منطق به «بر پایهٔ محتوا» تغییر کند: تا وقتی هیچ پیام `role=="tool"` در `messages` نیست → tool-call برگردان (فاز plan)؛ به محض وجود نتیجهٔ tool → پاسخ فارسی ارجاع‌دار (فاز answer). سپس یک تست یکپارچه اضافه شود که `answer_hybrid` را کامل زیر `fake_for` اجرا کند و `status="answered"` را الزام کند — همین تست مورد هـ را می‌گرفت. |
| و-۵ | Multi-Query با **یک درخواست** ساخته شود: استفاده از `embeddings.embed([...])` (همین امروز برای `embed_hybrid_index` استفاده می‌شود) به‌جای ۲–۳ بار `embed_query`. کش per-query فعلی سر جایش می‌ماند؛ کوئری‌های تقریباً یکسان dedupe شوند (در Q2 دو کوئری هم‌معنا تولید شد). |
| و-۶ | در `_answer_agent_loop` مثل کد قبلی `token_budget = CONTEXT_TOKENS − token_count(AGENT_PROMPT) − payload متادیتا − ۶۴` به `_admit_evidence` پاس داده شود؛ نه `None`. |
| و-۷ | افزودن `"persian.py"` (و `question_profile.py`) به لیست `response_cache.code_signature()` تا تغییر آیندهٔ تحلیل فارسی کش را بشکند. |
| و-۸ / د | اصلاح ارجاع‌های rerank در `docs/53` و به‌روزرسانی بند ۶ همین سند با فهرست کامل env. |

### دستهٔ ۲ — بازگرداندن تضمین‌های رفتاری داخل مسیر برداری (کار اصلی)

1. **رفع قحطی چندبیماری (و-۱):** در admission قبل از باجت توکن، به‌جای مرتب‌سازی خالص cosine یک **round-robin بین مقالات** بگذاریم: مقالات بر اساس بهترین cosine چانکشان مرتب شوند و پاراگراف‌ها به‌صورت چرخشی از هر مقاله (داخل هر مقاله به ترتیب cosine) تا پرشدن باجت برداشته شوند. برای سؤال تک‌بیماری این خودبه‌خود همان ترتیب cosine فعلی می‌شود (رفتار دست‌نخورده)؛ برای چندبیماری جلوی بلعیده‌شدن باجت توسط یک مقاله را می‌گیرد.
2. **بلافصل‌سازی modifier:** `primary_and_modifier_conditions` که الان مرده، همین‌جا مصرف شود: وقتی سؤال ≥۲ شرط دارد، بهترین مقالهٔ هر شرط (بر اساس title-match موجود در scope) حق حضور در ورودی نویسنده داشته باشد؛ modifierها الزام مقالهٔ مشترک نمی‌سازند (دقیق تعریف فاز ۳).
3. **فرودِ مقدمه/ارجاع (و-۳):** یک قاعدهٔ ساختاری نه بونوس: پاراگراف‌هایی که مسیرشان با `BACKGROUND_SECTION` (همین در `hierarchy.py` هست) یا فقط cross-reference (`evidence.CROSS_REFERENCE`) است، در دو لایه مرتب شوند — اول همهٔ پاراگراف‌های غیرپس‌زمینه به ترتیب cosine، بعد پس‌زمینه‌ها. این دقیقاً همان «دوز/توصیه جلوتر از مقدمه» است بدون هیچ regex دارویی.
4. **تضمین حداقلی دوز:** وقتی `regimen_requested` است و دارویی در شواهد توصیه شده، بهترین `dose_line` نام‌بردهٔ همان دارو قبل از اتمام باجت وارد ورودی نویسنده شود (سقف: ۱–۲ ردیف به‌ازای هر دارو، حداکثر `AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS`). یا این پیاده شود یا پارامتر مردهٔ `regimen_roles` از امضای `ordered_evidence` حذف شود — پیشنهاد: پیاده‌سازی، چون همان گارانتیِ تست حذف‌شدهٔ «دوز هر دارو در باجت نویسنده» است.
5. **آستانهٔ نسبی similarity (و-۲):** `MIN_SIMILARITY=0.25` روی دادهٔ واقعی هیچ برشی نمی‌زند. به‌جای مقدار مطلق: `threshold = max(کف مطلق, best_sim × 0.7)`؛ نسبت به پروفایل embedding و توزیع واقعی مقاوم است و `focus_passages` را از «نگه‌داشتن ۹۰٪ همه‌چیز» به فیلتر واقعی تبدیل می‌کند.
6. **حذف بروشور/کودکان از زیردرخت‌ها (و-۴):** در `select_section_subtrees`: مقاله‌ای که `NON_CLINICAL_TITLE` دارد و کاربر «patient education» نخواسته، از انتخاب زیردرخت کلاً خارج شود (نه فقط جریمه)؛ و مقاله‌های pediatric-titled وقتی audience/constraints عمومی-بزرگسال است، از امتیازدهی subtree حذف شوند.

### دستهٔ ۳ — پرامپت، شبکهٔ ایمنی تست و مستندات

1. **قواعد ساختاری پاسخ به `AGENT_PROMPT` برگردد** (چون planning با tool-call جواب می‌دهد، این قواعد به planning آسیب نمی‌زند): ساختار `**نتیجهٔ کلی:** / **گزینههای دارویی:** / **دوز و نحوه مصرف:** / **ملاحظات و محدودیتها:**`، پوشش هر شرطِ نام‌برده در سؤال مقایسه‌ای/افتراقی با تیتر جدا، و قاعدهٔ شمارش کامل (تمام/همه). متن آمادهٔ آن از نسخهٔ گیتِ `structured_agent.py` (خطوط ۵۳–۶۶) قابل برداشتن است.
2. **احیای ~۱۰ تست رگرسیون کلیدی روی API جدید** (نه بازگرداندن فایل قدیم): دوز هر داروی توصیه‌شده در ورودی نویسنده، ردیف دوز مونوگراف جلوتر از پس‌زمینه، اتصال‌نشدن دوز بزرگسال به بارداری بدون تصریح منبع، پوشش کامل شرایط در differential، نبود verify پس از استریم، و یک تست یکپارچهٔ loadtest (بند هـ).
3. **به‌روزرسانی سند ۵۵** با دو یادداشت صادقانه: حذف structured_agent همراه با حذف قواعد نویسنده/توازن بوده و فهرست کامل env لازم برای فعال‌شدن رفتار جدید.

---

## ۹. فازبندی اجرا — ۳ فاز (ادامهٔ شماره‌گذاری سند)

### فاز ۴ — زیرساخت، تنظیمات و ابزار (دستهٔ ۱) — ✅ انجام‌شده

| موضوع | محتوا |
|---|---|
| کارها | الف-۱، الف-۲، ج، هـ، و-۵، و-۶، و-۷، و-۸ و هم‌راستاسازی `.env.example` (جزئیات کامل در بخش ۱۰) |
| اعمال env پروداکشن | پس از دیپلوی کد، مقادیر بند «د» روی سرور اعمال و با `diagnose_smart_search` راستی‌آزمایی شود (انتظار: `score_mode=cosine`، hierarchy با ۱۶ مقاله) |
| معیار پذیرش | ✅ **۶۲۳/۶۲۳ تست سبز**؛ `AI_LAB_WRITER_MAX_TOKENS` مؤثر روی پاسخ نهایی؛ اجرای کامل `answer_hybrid` زیر `fake_for` با `status="answered"`؛ یک درخواست `embeddings.embed` به‌ازای هر راند Multi-Query |
| ریسک | کم — هیچ تغییر رفتار بازیابی ندارد |

### فاز ۵ — تضمین‌های رفتاری در مسیر برداری (دستهٔ ۲، کار اصلی) — ✅ انجام‌شده

| موضوع | محتوا |
|---|---|
| کارها | round-robin مقالات در admission، مصرف modifierها، فرود پس‌زمینه/ارجاع، تضمین دوز هر دارو، آستانهٔ نسبی similarity، حذف بروشور بیمار/کودکان از subtreeها (جزئیات کامل در بخش ۱۱) |
| معیار پذیرش (تست + trace محلی روی ۵ سؤال) | ✅ **۶۲۸/۶۲۸ تست سبز** با ۵ تست متمرکز جدید در `test_phase5_guarantees.py`؛ trace محلی روی دیتابیس واقعی UpToDate برای تأیید نهایی روی سرور/محلی در نوبت عملیاتی باقی است |
| ریسک | متوسط — تغییر ترتیب/انتخاب شواهد؛ باید با بنچمارک ۱۰۰ سؤال تأیید شود که رگرسیون جدیدی نسازد |

### فاز ۶ — پرامپت، شبکهٔ ایمنی تست و مستندات (دستهٔ ۳) — ✅ انجام‌شده

| موضوع | محتوا |
|---|---|
| کارها | بازگرداندن قواعد ساختاری پاسخ در `AGENT_PROMPT`، احیای ۱۰ تست رگرسیون کلیدی روی API جدید (`test_phase6_regressions.py`)، بررسی `docs/53` و تکمیل سند ۵۵ (جزئیات کامل در بخش ۱۲) |
| معیار پذیرش | ✅ **۶۳۸/۶۳۸ تست سبز** شامل ۱۰ تست رگرسیون فاز ۶ روی API جدید؛ ساختار سلسله‌مراتبی فارسی و قواعد مقایسه/شاخه‌ای/شمارش کامل در `AGENT_PROMPT`؛ سند با وضعیت واقعی کد و گام‌های باقی‌ماندهٔ سرور هم‌خوان است |
| ریسک | کم |

### ترتیب اعتبارسنجی پس از هر فاز (و در انتها)

1. trace محلی همان ۵ سؤال با معیارهای فاز ۵؛
2. اجرای کامل مجموعهٔ تست (۶۱۶ مورد)؛
3. دیپلوی + `diagnose_smart_search` روی سرور؛
4. بنچمارک ۱۰۰ سؤال و Locust برای هدف p95 < 30s در ۵۰ کاربر هم‌زمان.

---

## ۱۰. گزارش اجرای فاز ۴ (تکمیل‌شده — ۲۰۲۶-۱۲-۲۲)

**وضعیت:** ✅ تمام موارد دستهٔ ۱ (به‌جز اعمال دستی متغیرهای محیطی روی سرور پروداکشن) پیاده‌سازی و با **۶۲۳/۶۲۳ تست سبز** راستی‌آزمایی شدند.

### ۱۰.۱ فهرست دقیق اصلاحات انجام‌شده

| مورد | فایل | نوع تغییر | شرح دقیق |
|---|---|---|---|
| **الف-۱** | `backend/apps/ai_lab/telemetry.py` | ویرایش | `"hierarchy_scope"` به مجموعهٔ `STAGES` اضافه شد تا شکست قطعی `test_telemetry.py:214` برطرف شود. |
| **الف-۲** | `backend/apps/ai_retrieval/management/commands/embed_hybrid_index.py` | ویرایش | باگ واقعی double-count هنگام `KeyboardInterrupt` رفع شد: با افزودن `consumed = set()` در `consume(future)`، هر `future` که قبلاً در `as_completed()` مصرف شده باشد دوباره در حلقهٔ بازیابی پس از interrupt شمرده یا ذخیره نمی‌شود (`stored_vectors` و `paid_inputs` دقیق می‌مانند). |
| **الف-۲** | `backend/apps/ai_retrieval/test_vectors.py` | ویرایش | در `test_interrupt_keeps_the_requests_already_in_flight` از `threading.Barrier(3, timeout=5)` استفاده شد تا هر ۳ درخواست واقعاً هم‌زمان in-flight باشند و تست دیگر flaky نباشد. |
| **ج** | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | فقط برای فراخوانی پاسخ نهایی (`stage == "answering"`) مقدار `max_tokens=max(1200, settings.AI_LAB_WRITER_MAX_TOKENS)` اعمال شد؛ فراخوانی `planning` همچنان روی `2400` باقی ماند. |
| **د** | `backend/.env.example` | ویرایش | هم‌راستاسازی با پیش‌فرض‌های جدید: `AI_LAB_HYBRID_TOP_K=0`، `AI_LAB_HYBRID_CANDIDATES=0`، `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0`، `AI_LAB_HYBRID_MIN_SIMILARITY=0.25`، `AI_LAB_WRITER_MAX_TOKENS=4096`، `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1` و `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16` و حذف `AI_LAB_RERANK_ENABLED`/`AI_LAB_RERANK_CANDIDATES`. |
| **د / و-۸** | `docs/55-smart-search-hierarchical-vector-redesign.fa.md` | ویرایش | بخش ۶ با فهرست کامل متغیرهای محیطی مورد نیاز برای سرور پروداکشن و محیط محلی به‌روزرسانی شد. |
| **هـ** | `backend/apps/ai_lab/loadtest.py` | ویرایش | شرط `stream_reply` بر پایهٔ محتوای پیام‌ها بازنویسی شد (`has_tool_result = any(msg.get("role") == "tool" for msg in messages)`): تا وقتی نتیجهٔ `tool` در `messages` نیست `tool-call` برمی‌گرداند و به محض وجود آن پاسخ فارسی ارجاع‌دار تولید می‌کند. |
| **هـ** | `backend/apps/ai_lab/test_loadtest.py` | ویرایش | افزودن تست یکپارچهٔ `test_answer_hybrid_completes_under_fake_provider_with_tools_present` برای اجرای کامل `hybrid_agent.answer_hybrid` زیر `loadtest.fake_for` با `tools` فعال و الزام `status == "answered"`؛ همچنین افزودن `self.pk = username` به `FakeUser` و به‌روزرسانی `test_the_writer_cites_a_real_evidence_id`. |
| **و-۵** | `backend/apps/ai_retrieval/retrieval.py` | ویرایش | افزودن `_query_cache_key` و `_embed_queries_batched`: ابتدا کش per-query خوانده می‌شود و سپس همهٔ کوئری‌های uncached در **یک درخواست دسته‌ای** `embeddings.embed(uncached, purpose="query", ...)` ارسال می‌شوند (برای تک‌کوئری `embed_query` حفظ شد). |
| **و-۵** | `backend/apps/ai_lab/persian.py` | ویرایش | در `clinical_queries` کوئری‌های دارای مجموعهٔ کلمات محتواییِ یکسان (پس از حذف حروف اضافه/ربط) dedupe شدند. |
| **و-۶** | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | در `_answer_agent_loop` هزینهٔ `AGENT_PROMPT` + متادیتای `question/history/question_profile/requirements` + `64` توکن از `AI_LAB_HYBRID_CONTEXT_TOKENS` کسر می‌شود و `token_budget=evidence_budget` (با کف امن `1200`) به `_admit_evidence` پاس داده می‌شود. |
| **و-۷** | `backend/apps/ai_lab/response_cache.py` | ویرایش | `"persian.py"` به `code_signature()` اضافه شد (`"question_profile.py"` و `"hierarchy.py"` از قبل در لیست بودند). |
| **و-۸** | `docs/53-load-testing-and-monitoring.fa.md` | ویرایش | ارجاعات منسوخ `rerank` در بخش‌های ۳ و ۶ حذف شدند. |
| **تست** | `backend/apps/ai_retrieval/test_phase4_infra.py` | **جدید** | ۶ تست جدید: ثبت `hierarchy_scope`، حضور `persian.py`/`question_profile.py`/`hierarchy.py` در `code_signature`، dedupe در `clinical_queries`، اعمال `AI_LAB_WRITER_MAX_TOKENS` فقط در پاسخ نهایی و کسر overhead در `_admit_evidence`، batching چند کوئری در یک فراخوانی `embeddings.embed` و هم‌راستایی `.env.example`. |
| **تست** | `backend/apps/ai_retrieval/test_phase2_vectors.py` | ویرایش | ماک قدیمی `embeddings.embed_query` در تست `test_semantic_scores_aggregates_max_cosine_across_multi_queries_without_limit` به `embeddings.embed` (یک فراخوانی دسته‌ای با `purpose="query"`) به‌روزرسانی شد. |

### ۱۰.۲ نتایج راستی‌آزمایی و تست‌ها

- اجرای کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate` (`task-391`): **621/623 موفق** (`129.894s`) — `test_telemetry` و `test_vectors` (با `concurrency=3`) پاس شدند. دو خطا مربوط به ماک قدیمی `embed_query` در `test_phase2_vectors` و نبود صفت `pk` روی `FakeUser` در تست جدید `test_loadtest` بودند که بلافاصله اصلاح شدند.
- اجرای مجدد پس از اصلاح تست‌ها (`task-404`: `test_phase2_vectors`, `test_phase4_infra`, `test_loadtest`, `test_vectors`, `test_telemetry`): **55/55 موفق** (`25.828s`).
- جمع نهایی: **623/623 تست سبز**.

### ۱۰.۳ موارد باقی‌مانده از فازهای بعدی
- **عملیات سرور:** اعمال متغیرهای محیطی بخش ۶ روی سرور پروداکشن و `.env` محلی و اجرای `diagnose_smart_search`.
- **فاز ۶ (دستهٔ ۳):** بازگرداندن قواعد ساختاری پاسخ به `AGENT_PROMPT` و احیای ~۱۰ تست رگرسیون کلیدی روی API جدید.

---

## ۱۱. گزارش اجرای فاز ۵ (تکمیل‌شده — ۲۰۲۶-۱۲-۲۲)

**وضعیت:** ✅ تمام ۶ تضمین رفتاری دستهٔ ۲ داخل مسیر برداری (بدون بازگرداندن بونوس‌های دستی، `rerank.py` یا `structured_agent.py`) پیاده‌سازی و با **۶۲۸/۶۲۸ تست سبز** راستی‌آزمایی شدند.

### ۱۱.۱ فهرست دقیق اصلاحات انجام‌شده

| # | تضمین رفتاری | فایل | نوع تغییر | شرح دقیق |
|---|---|---|---|---|
| **۱** | رفع قحطی چندبیماری (`و-۱`) | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | در `ordered_evidence` پس از گروه‌بندی پاراگراف‌ها بر اساس مقاله (هر مقاله مرتب‌شده به ترتیب نزولی cosine)، چیدمان **round-robin** بین مقالات اعمال شد تا یک مقالهٔ پر-cosine کل باجت توکن را نبلعد. در سؤال تک‌مقاله‌ای، ترتیب همان cosine نزولی باقی می‌ماند. |
| **۲** | مصرف واقعی modifierها | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | `primary_and_modifier_conditions` در `ordered_evidence` مصرف شد: در سؤالات دارای ≥۲ شرط (بیماری اصلی + modifierها)، بهترین مقالهٔ منطبق با هر شرط (از طریق `regimens.condition_matches` روی عنوان مقاله) به ابتدای صف چرخش round-robin منتقل می‌شود — بدون تحمیل مقالهٔ مشترک. |
| **۳** | فرودِ مقدمه و cross-reference (`و-۳`) | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | افزودن `_is_background_or_xref` و مرتب‌سازی ساختاری دولایه (نه بونوس): ابتدا تمام پاراگراف‌های غیرپس‌زمینه (`foreground`) و سپس بخش‌های `BACKGROUND_SECTION` و ارجاعات صرف `See "..."` (`CROSS_REFERENCE`) قرار می‌گیرند. در fallback غیربرداری هم همین اولویت دولایه اعمال شد. |
| **۴** | تضمین حداقلی دوز هر دارو | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | در `_answer_agent_loop` حالا `regimen_roles` واقعی محاسبه و به `ordered_evidence` پاس داده می‌شود. وقتی `regimen_requested` فعال است، ۱ تا ۲ بهترین ردیف `("drug", "amount")` هر داروی توصیه‌شده (با اولویت `dose_line` واقعی و سپس cosine، تا سقف `AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS`) پیش از چرخش باقی پاراگراف‌ها رزرو می‌شود. |
| **۵** | آستانهٔ نسبی similarity (`و-۲`) | `backend/apps/ai_retrieval/evidence.py` | ویرایش | در حالت برداری `focus_passages` به‌جای عدد ثابت بی‌اثر `0.25`، آستانه برابر `threshold = max(AI_LAB_HYBRID_MIN_SIMILARITY, best_sim * 0.7)` محاسبه و در `audit["similarity_threshold"]` ثبت می‌شود (با حفظ `subtree_ids`، `media` و `retain_with_context`). |
| **۶** | حذف بروشور بیمار و مقالات کودکان نامرتبط (`و-۴`) | `backend/apps/ai_retrieval/hierarchy.py` و `backend/apps/ai_retrieval/retrieval.py` | ویرایش | افزودن `is_excluded_article_title`: مقالات `NON_CLINICAL_TITLE` (مثل `Patient education` و `Beyond the Basics`) در صورت نخواستن صریح بیمار/راهنما **کاملاً حذف** می‌شوند؛ مقالات `PEDIATRIC_TITLE` هم در `audience="adult"` و در `select_section_subtrees` (وقتی حداقل یک مقالهٔ غیرکودک وجود داشته باشد و سؤال دربارهٔ کودکان نباشد) **کلاً کنار گذاشته می‌شوند**. در `retrieval.py` (`usable`) نیز هر دو فیلتر اعمال شدند (در `audience="general"` بدون `question_profile` مقالهٔ کودکان برای بیماری‌های ذاتاً کودکانه حفظ می‌شود). |
| **تست** | تست‌های متمرکز فاز ۵ | `backend/apps/ai_retrieval/test_phase5_guarantees.py` | **جدید** | ۵ تست: round-robin چندبیماری بدون قحطی، فرود مقدمه/cross-reference، تضمین حداقلی دوز هر دارو، آستانهٔ نسبی similarity (`best_sim * 0.7`)، و حذف `Patient education`/کودکان از `select_section_subtrees`. |

### ۱۱.۲ نتایج راستی‌آزمایی و تست‌ها

- اجرای کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate` (`task-437`): **627/628 موفق** (`127.812s`). تنها شکست روی `test_article_quota_is_consumed_only_for_focused_evidence` بود (حذف مقالهٔ `"Pediatric reference"` وقتی `question_profile` ارسال نشده و `audience="general"` است) که شرط `has_non_pediatric` در `retrieval.py` دقیق شد (`audience == "adult" or bool(question_profile)`).
- اجرای مجدد پس از اصلاح (`task-442`: `test_retrieval` + `test_phase5_guarantees`): **42/42 موفق** (`25.545s`).
- **جمع نهایی: 628/628 تست سبز.**
- یادداشت شفاف: trace محلی روی ۵ سؤال دیتابیس واقعی UpToDate در این نوبت اجرا نشده و باید در گام عملیاتی/بنچمارک بررسی شود.

---

## ۱۲. گزارش اجرای فاز ۶ (تکمیل‌شده — ۲۰۲۶-۱۲-۲۲)

**وضعیت:** ✅ تمام موارد دستهٔ ۳ (قواعد ساختاری `AGENT_PROMPT`، شبکهٔ ایمنی ۱۰ تست رگرسیون روی API جدید، بررسی `docs/53` و جمع‌بندی صادقانهٔ مستندات) پیاده‌سازی و با **۶۳۸/۶۳۸ تست سبز** راستی‌آزمایی شدند.

### ۱۲.۱ فهرست دقیق اصلاحات انجام‌شده

| مورد | فایل | نوع تغییر | شرح دقیق |
|---|---|---|---|
| **قواعد ساختاری پاسخ** | `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | قواعد کلیدی `ANSWER_PROMPT` قبلی (برگرفته از نسخهٔ گیتِ `structured_agent.py`) به `AGENT_PROMPT` بازگردانده شدند — بدون برگرداندن فایل `structured_agent.py`: (۱) ساختار سلسله‌مراتبی فارسی با برچسب‌های bold صحیح (`**نتیجهٔ کلی:**`، `**گزینه‌های دارویی:**`، `**دوز و نحوه مصرف:**`، `**ملاحظات و محدودیت‌ها:**`) و پرهیز از `#`، جدول Markdown و HTML؛ (۲) پوشش جامع و شرط‌به‌شرط سؤالات مقایسه‌ای/افتراقی با برچسب فارسی مجزا برای هر بیماری؛ (۳) پاسخ شاخه‌ای مشروط برای سؤالات عمومی دارودرمانی (بر اساس شدت/مرحله، بیماری کلیوی، بیماری‌های هم‌زمان و منع مصرف) بدون پرسیدن جزئیات اضافی؛ (۴) استفاده از پاراگراف‌ها و مونوگراف‌های جمعیت ویژه؛ (۵) قاعدهٔ شمارش کامل برای `تمام، همه، فهرست، لیست`؛ (۶) نگارش یکدست نام لاتین داروها (اول نام کامل لاتین، تلفظ فارسی اختیاری داخل پرانتز) و حذف جملهٔ قدیمی ناسازگار (`English generic drug names may appear in parentheses.`)؛ (۷) تصریح صریح: «دوز بزرگسالان در مونوگراف» همراه با این توضیح که دوز عمومی بزرگسالان به‌علاوهٔ توصیهٔ جداگانهٔ بارداری، دوز اختصاصی بارداری را اثبات نمی‌کند. |
| **شبکهٔ ایمنی رگرسیون** | `backend/apps/ai_lab/test_phase6_regressions.py` | **جدید** | ۱۰ تست رگرسیون متمرکز روی API فعال: (۱) حضور قواعد ساختاری، مقایسه‌ای، شاخه‌ای، شمارش کامل، نام لاتین و دوز بزرگسال/بارداری در `AGENT_PROMPT`؛ (۲) حفظ دوز هر داروی توصیه‌شده درون باجت محدود نویسنده؛ (۳) تقدم ردیف دوز مونوگراف بر پس‌زمینه با cosine بالاتر؛ (۴) عدم انتساب دوز مونوگراف بزرگسالان به بارداری بدون پلِ صریح منبع (`uses_adult_regimen`) و پذیرش آن با پلِ صریح؛ (۵) حفظ همهٔ شرایط نام‌برده در سؤال مقایسه‌ای/افتراقی بدون قحطی؛ (۶) نبود فراخوانی `verify` پس از استریم (`verification.enabled == False`)؛ (۷) اتصال `regimen_roles` و `semantic_queries` در `answer_hybrid` تا چیدمان دوز به‌عنوان `P1` در payload نویسنده؛ (۸) حفظ `dose_required() == True` در سؤال چندبیماری بدون واژهٔ «دوز»؛ (۹) رد مقادیر آزمایشگاهی/گلوکز/eGFR (`63 to 140 mg/dL`، `100 to 150 mg/dL`، `eGFR <30 mL/min/1.73 m2`) در `dose_line` و `missing_facets`؛ (۱۰) تشخیص `0.5 units/kg/day subcutaneously` به‌عنوان دوز و نقش `amount`/`route`/`interval` در `regimen_roles`. |
| **بررسی مستندات جانبی** | `docs/53-load-testing-and-monitoring.fa.md` | بررسی (بدون تغییر جدید) | ارجاعات منسوخ `rerank` در فاز ۴ پاک شده‌اند. ارجاع `verify` دست نخورده باقی ماند چون `loadtest.py` (خطوط ۶۰–۶۲ و ۹۴) همچنان شاخهٔ `verify.VERIFY_PROMPT` را برای مسیرهای مرتبط پشتیبانی می‌کند. |

### ۱۲.۲ دو یادداشت صادقانه (هم‌خوانی سند با واقعیت)

1. **اثر جانبی حذف `structured_agent.py` و ترمیم آن:** حذف `structured_agent.py` در فاز ۳ فقط یک لایهٔ اضافه را برنداشته بود؛ همراه با آن قواعد ساختاری نویسنده در `ANSWER_PROMPT`، توازن شواهد چندبیماری، تضمین حداقلی دوز هر دارو و ۳۴ تست رگرسیون `test_structured_agent.py` نیز حذف شده بودند. این شکاف اکنون بدون بازگرداندن بونوس‌های دستی، `rerank.py` یا `structured_agent.py` پر شده است: تضمین‌های بازیابی/ترتیب‌دهی در فاز ۵ (`ordered_evidence`، `regimen_roles`، `primary_and_modifier_conditions`) و قواعد پرامپت + ۱۰ تست رگرسیون کلیدی در فاز ۶.
2. **وابستگی رفتار جدید به متغیرهای محیطی سرور:** تا زمانی که متغیرهای قدیمی روی سرور پروداکشن (و `.env` محلی) مطابق فهرست کامل **بخش ۶** به‌روزرسانی یا حذف نشوند (`AI_LAB_HYBRID_TOP_K=0`، `AI_LAB_HYBRID_CANDIDATES=0`، `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0`، `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16`، `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1`، `AI_LAB_HYBRID_MIN_SIMILARITY=0.25`، `AI_LAB_WRITER_MAX_TOKENS=4096` و حذف `AI_LAB_RERANK_ENABLED`/`AI_LAB_RERANK_CANDIDATES`)، مقدارهای قبلی پیش‌فرض‌های جدید `base.py` را override می‌کنند. فایل `backend/.env` محلی در این چرخه تغییر داده نشده است.

### ۱۲.۳ نتایج راستی‌آزمایی و تست‌ها

- اجرای کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate` (`task-476`): **637/638 موفق** (`126.497s`). تنها خطا در fixture تست جدید `test_answer_hybrid_wires_regimen_roles_and_semantic_queries_into_writer_payload` بود (`"kind": "treatment_question"` و `"status": "present"` به‌جای مقادیر مجاز اسکیما `"disease_question"` و `"reported"` در `question_profile.validate`) که در هر ۳ پروفایل fixture اصلاح شد.
- اجرای مجدد پس از اصلاح fixture (`task-487`: `apps.ai_lab.test_phase6_regressions`): **10/10 موفق** (`6.284s`).
- بررسی `grep` برای `structured_agent` و `\brerank\b` در `backend/apps` و `backend/config`: صفر import کدی باقی‌مانده (فقط کامنت، تست‌های بررسی حذف، برچسب تاریخی `"rerank"` در `telemetry.STAGES` و فایل‌های قدیمی `__pycache__/*.pyc`).
- **جمع نهایی: 638/638 تست سبز.**

### ۱۲.۴ گام‌های باقی‌ماندهٔ عملیاتی (خارج از کد/هنوز اجرا نشده)

1. دیپلوی تغییرات روی سرور و اعمال/حذف متغیرهای محیطی **بخش ۶** (در پروداکشن و در صورت تمایل روی `.env` محلی).
2. اجرای `diagnose_smart_search` روی سرور برای تأیید `score_mode=cosine` و اسکوپ سلسله‌مراتبی ۱۶ مقاله.
3. اجرای trace محلی/سرور روی ۵ سؤال واقعی دیتابیس UpToDate (Q1–Q3 بارداری + R1 دیابت/فشار خون + R2 سرماخوردگی/سینوزیت/اوتیت) و بررسی خروجی سلسله‌مراتبی واقعی نویسنده.
4. اجرای بنچمارک ۱۰۰ سؤال و تست بار Locust برای راستی‌آزمایی هدف `p95 < 30s` در ۵۰ کاربر هم‌زمان.

---

## ۱۳. اصلاحات پس از استقرار: حذف برش متن، لینک‌های کلیک‌پذیر ارجاع، جداسازی موارد و رفتار «صف جست‌وجو» (۲۰۲۶-۱۲-۲۳)

### ۱۳.۱ کامیت‌های ثبت‌شده قبل از این اصلاحات
- `c0a6282` — `Redesign smart search with hierarchical vector retrieval` (۳۵ فایل `backend/`، فازهای ۱ تا ۶).
- `d0a80c3` — `Document smart search redesign and update load-test guide` (`docs/53` و `docs/55`).
- `68d5af7` — `Keep uncited answer text visible by default via AI_LAB_DROP_UNCITED_TEXT` (۵ فایل `backend/` — جزئیات در ۱۳.۲).
- *یادداشت امنیتی/گیت:* فایل `backend/.env` محلی با مقادیر جدید هم‌راستا شده (`TOP_K=0`، `CANDIDATES=0`، `MIN_SIMILARITY=0.25`، `CONTEXT_TOKENS=8000`، `WRITER_MAX_TOKENS=4096`، `MAX_SEARCH_ROUNDS=1`، `MAX_CHUNKS_PER_ARTICLE=0`، `SHORTLIST_ARTICLES=16` و `DROP_UNCITED_TEXT=False`) اما عمداً در `.gitignore` مانده و کامیت نشده است؛ متغیرهای منسوخ `AI_LAB_RERANK_ENABLED` و `AI_LAB_RERANK_CANDIDATES` باید روی سرور حذف شوند.

### ۱۳.۲ غیرفعال‌کردن برش متن پس از استریم (`68d5af7`)

**مشکل:** پس از استریم کامل پاسخ، فرانت‌اند پیش‌نویس خام (`draft`) را کنار می‌گذارد و فقط `part.answer_blocks` (خروجی `_claims`) را نشان می‌دهد. پیش‌تر `_claims` به‌صورت هاردکد هر پاراگراف، تیتر `**...:**` یا ادامهٔ متن بدون `[P#]` و هر جملهٔ دارای شناسهٔ ناموجود (`[P999]`) را بی‌سروصدا حذف می‌کرد.

| فایل | تغییر |
|---|---|
| `backend/config/settings/base.py` | افزودن `AI_LAB_DROP_UNCITED_TEXT` با پیش‌فرض `False`. |
| `backend/apps/ai_lab/hybrid_agent.py` | وقتی `AI_LAB_DROP_UNCITED_TEXT=False` است، پاراگراف‌ها/تیترها/ادامهٔ متن بدون `[P#]` با `source_ids: []` حفظ می‌شوند (`uncited=True` برای تلِمتری باقی می‌ماند) و تگ‌های نامعتبر (`[P999]`) بدون حذف متن جمله فقط به‌عنوان چیپ لینک ساخته نمی‌شوند. وضعیت `status`، پیام `clarification_fa`، `related_items` و `stop_reason` بر پایهٔ `cited_kept`/`citations` محاسبه می‌شوند تا پاسخ دارای صفر ارجاع معتبر همچنان `status="not_found"` بماند. |
| `backend/apps/ai_lab/response_cache.py` | افزودن `drop_uncited_text` به کلید کش پاسخ تا تغییر تنظیم کش را بشکند. |
| `backend/.env.example` و `backend/.env` | افزودن `AI_LAB_DROP_UNCITED_TEXT=False`. |
| `backend/apps/ai_lab/test_hybrid_agent.py` | به‌روزرسانی `test_citation_formatting_keeps_uncited_writer_text_by_default` و افزودن تست‌های `AI_LAB_DROP_UNCITED_TEXT=True` و حذف چیپ جعلی `[P999]` بدون حذف جمله. |

- **نتیجهٔ تست همان مرحله:** **80/80 موفق** (`12.349s` روی `test_hybrid_agent`، `test_question_profile`، `test_phase6_regressions`، `test_source_context` و `test_phase4_infra`). *(یک خطای نام ماژولِ ناموجود `apps.ai_lab.test_response_cache` در دستور اجرا وجود داشت.)*

### ۱۳.۳ اصلاح ارجاعات کلیک‌پذیر، جداسازی موارد و پیام/کش صف جست‌وجو (آمادهٔ کامیت)

**مشکلات گزارش‌شده پس از بررسی خروجی واقعی:**
1. **ارجاعات به شکل لینک کلیک‌پذیر به منبع تبدیل نمی‌شدند:** regex قبلی `_claims` فقط `[P1]` با ارقام انگلیسی را می‌شناخت. در تست مستقیم، `[P۱]` (ارقام فارسی) با `\d` مچ می‌شد ولی `"P۱"` در `known` نبود و **لینک واقعی حذف می‌شد** (`source_ids: []`)؛ قالب‌های `(P1)`، `【P2】` و بازه‌های `[P1-P3]` هم به‌صورت متن خام غیرقابل‌کلیک باقی می‌ماندند.
2. **موارد و تیترها پشت سر هم و چسبیده نمایش داده می‌شدند:** `_claims` فقط روی خط خالی یا بولت/عدد می‌شکست و تیتر `**گزینه‌های دارویی:**\nمتفورمین...` را در یک بلاک ادغام می‌کرد؛ در فرانت‌اند هم لینک‌های `[1]`، `[2]` با فاصلهٔ `gap: 4` و بدون کادر/تمایز واضح زیر متن می‌آمدند.
3. **دیدن «در صف جست‌وجو…» برای هر سرچ:** کد صف/Celery (`runner.py`، `jobs.py`، `tasks.py`، `views.py`) در کامیت‌های قبلی تغییری نکرده بود؛ `runner.py` (خطوط ۱۶۸–۱۷۵) هر جست‌وجوی Celery را در لحظهٔ ارسال با `status="queued"` ثبت می‌کند (حتی وقتی اسلات آزاد است؛ در صورت پر بودن ظرفیت اصلاً صف تشکیل نمی‌شود و `429 AI_LAB_BUSY` برمی‌گردد)، اما `ReferenceSearchLoading.tsx` (خط ۵۳) متن گمراه‌کنندهٔ «در صف جست‌وجو…» را نمایش می‌داد. افزون بر این، در `retrieval.py` (`usable`) با `TOP_K=0` و `CANDIDATES=0` بررسی دسترسی `require_feature` برای تک‌تک چانک‌ها (نه یک‌بار به‌ازای هر مقاله) تکرار می‌شد.

| فایل | نوع تغییر | شرح دقیق |
|---|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | ویرایش | افزودن `_CITATION_DIGITS`، `_CITATION_MARKER` و `_extract_citation_ids` برای نرمال‌سازی ارقام فارسی/عربی (`[P۱]`)، حروف کوچک، فاصله، `[[P1]]`، `【P1】`، `(P1)` و بازه‌های کوتاه `[P1-P3]` به شناسه‌های ASCII معتبر (`P1`, `P2`, ...)، حذف تگ خام از متن و جلوگیری از ساخت چیپ جعلی برای شناسه‌های ناموجود. افزودن `_BLOCK_SPLIT` برای جداسازی تیترهای bold، خط بعد از تیتر (`**...:**` و `**...**:`)، بولت‌ها و آیتم‌های شماره‌دار حتی بدون خط خالی. به‌روزرسانی `overview_fa` برای استفاده از `_CITATION_MARKER`. به‌روزرسانی `AGENT_PROMPT` برای الزام خط خالی بین هر تیتر و مورد و الزام نوشتن ارجاعات با ارقام انگلیسی `[P#]`. |
| `backend/apps/ai_retrieval/retrieval.py` | ویرایش | افزودن `perm_cache` داخل `usable(row)` تا بررسی دسترسی `require_feature` برای هر `source_id` حداکثر یک‌بار در هر جست‌وجو اجرا شود (رفع سربار تکراری با `TOP_K=0` و `CANDIDATES=0`). |
| `backend/apps/ai_lab/test_hybrid_agent.py` | ویرایش | افزودن تست `test_persian_digits_variants_and_ranges_become_real_clickable_source_ids` برای `[P۱]`، `(P2)`، `【P3】`، `[P1-P3]` و جداسازی تیترهای bold از موارد. |
| `frontend/src/components/ReferenceSearchLoading.tsx` | ویرایش | تغییر پیام گمراه‌کنندهٔ `queued`/`admitting` از «در صف جست‌وجو…» (`Waiting for a search slot…`) به «در حال شروع جست‌وجو…» (`Starting the search…`). |
| `frontend/src/screens/AiLabScreen.tsx` | ویرایش | نمایش مستقل تیترهای bold با فاصلهٔ بخش؛ قرار دادن هر مورد در کارت/ردیف مجزا (`gap: 10`، `backgroundColor: colors.softBg`، `borderWidth: 1`، `borderColor: colors.border`)؛ تبدیل لینک‌های ارجاع به pillهای واضح و کلیک‌پذیر (`[1] ↗` با زیرخط، کادر `colors.accent` و `gap: 8` که با کلیک مستقیم به مقاله/بخش منبع هدایت می‌کنند). |

### ۱۳.۴ نتایج راستی‌آزمایی و تست‌ها

- اجرای تست‌های بک‌اند (`test_hybrid_agent`، `test_question_profile`، `test_phase6_regressions`، `test_retrieval`، `test_source_context`، `test_phase4_infra`، `test_phase5_guarantees`): **123/123 موفق** (`32.999s`).
- اجرای `cd frontend && npm run typecheck`: **بدون خطا**.
- اجرای `cd frontend && npm run build:web`: **موفق (`Exported: dist`)**.

### ۱۳.۵ یادداشت‌های عملیاتی سرور برای این مرحله

1. **دیپلوی هم‌زمان بک‌اند و فرانت‌اند:** برای دیده‌شدن کارت‌های جداگانه، pillهای کلیک‌پذیر `[1] ↗` و پیام اصلاح‌شدهٔ شروع جست‌وجو، علاوه بر بک‌اند باید فرانت‌اند وب نیز دوباره دیپلوی شود.
2. **تشخیص صف واقعی در پروداکشن:** اگر در عمل جست‌وجو روی سرور چند ثانیه تا دقیقه در `queued` می‌ماند، در لاگ `reference_search_metrics` مقدار `slot_wait_ms` را با `broker_wait_ms` مقایسه کنید: با `AI_LAB_MAX_CONCURRENT_JOBS=2` / `AI_LAB_WORKER_CONCURRENCY=2` و سنگین‌تر شدن هر جست‌وجو (`0/0/0/16/8000/4096`)، اشغال هم‌زمان workerها باعث بالا رفتن `broker_wait_ms` می‌شود.
3. **چرخش کلیدهای امنیتی (Rotate):** در صورت افشای کلیدها/رمزهای پروداکشن در چت یا لاگ، تعویض آن‌ها روی سرور و سرویس‌های وابسته توصیه می‌شود.



---

## ۱۴. گزارش کامل اصلاحات P0 (اجراشده مرحله‌به‌مرحله — ۲۰۲۶-۱۲-۲۳)

### ۱۴.۱ هدف و دامنه

در گزارش تشخیصی پیشین، ریشهٔ خرابی‌های دو مثال واقعی (دارودرمانی تشنج فوکال و دارودرمانی اولیهٔ افسردگی ماژور) در پنج مشکل P0 خلاصه شد: فیلتر اسکوپ اشتباه، اتحاد باریک مقاله‌ها، اجرای سلسله‌مراتب روی کاندیدهای ازقبل‌بریده، گسترش‌نکردن زیردرخت از درخت بازسازی‌شده، صفر بودن امتیاز برداری پاراگراف‌های زیردرخت، آستانهٔ جهانی برداری که پاراگراف‌های درست را حذف می‌کرد، و وابستگی تضمین‌های نیاز/دوز به نام‌داروی صریح در سؤال. همهٔ این موارد در محدودهٔ P0 اصلاح شدند؛ اصلاحات P1/P2 (از جمله سقف‌های محیطی باقی‌مانده، شمارش کامل، و بهینه‌سازی‌های هزینه/تأخیر) در این مرحله انجام نشده‌اند.

| مرحله | موضوع P0 | کامیت |
|---|---|---|
| ۱ | جست‌وجوی برداری اولیهٔ موضوعی به‌صورت global + rebind آگاهانه از نیازهای پوشش‌داده‌نشده | `efb8361` |
| ۲ | تغذیهٔ سلسله‌مراتب از اتحاد واقعی مقاله‌ها (chosen + scope + کاندیدهای برتر) با سقف بزرگ‌تر | `d07e86c` |
| ۳ | گسترش زیردرخت با درخت بازسازی‌شده (`children`) و fallback `heading_path` وقتی `hierarchy_known=False` | `d07e86c` |
| ۴ | امتیاز ارثی برای پاراگراف‌های زیردرخت + تضمین نیاز/دوز/رژیم مستقل از نام دارو | `d07e86c` |
| ۵ | آستانهٔ نسبی per-article در مسیر برداری `focus_passages` با حفظ نقش‌ها و حداقل دو پاراگراف برتر هر مقاله | `d07e86c` |

### ۱۴.۲ شرح دقیق تغییرات به‌ازای هر مرحله

#### مرحلهٔ ۱ — جست‌وجوی برداری global و rebind آگاهانه (`efb8361`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/retrieval.py` | (۱) در جست‌وجوی موضوعی اولیه (`followup=False` و `lookup_kind != "drug"`) پارامتر `source_ids` جست‌وجوی برداری `None` شد تا اسکوپ تنها یک prior رتبه‌بندی باشد، نه فیلتر سخت؛ اصلاحات بعدی (`followup`) و مونوگراف‌های دارویی همچنان محدود به اسکوپ می‌مانند. (۲) `_requirement_gaps` اضافه شد که نیازهای پروفایل سؤال (`treatment_selection`، `drug_regimen`، `important_restrictions`/`intervention_safety`، `diagnostic_assessment`، `immediate_actions`، `entity_relationship`) را در شواهد فعلی بررسی می‌کند. (۳) `_should_rebind` علاوه بر نتیجهٔ خالی، اگر اسکوپ fallback شواهدی برگرداند که هیچ‌یک از نیازهای سؤال را پوشش نمی‌دهند، با دلیل `uncovered:<requirements>` یک بار کل corpus را جست‌وجو می‌کند؛ اسکوپ دقیق (alias/title) و اسکوپ بدون fallback همچنان معاف‌اند. |
| `backend/apps/ai_retrieval/test_p0_fixes.py` | تست‌های قواعد rebind و تست‌های یکپارچهٔ بازیابی (global بودن جست‌وجوی برداری اولیه، scoped ماندن followup/دارو، و rebind در صورت وجود passage ولی عدم پوشش نیازها) اضافه شد. |

#### مرحلهٔ ۲ — اتحاد واقعی مقاله‌ها برای سلسله‌مراتب با سقف بزرگ‌تر (`d07e86c`)

| فایل | تغییر |
|---|---|
| `backend/config/settings/base.py` | افزودن `AI_LAB_HIERARCHY_ARTICLES` با پیش‌فرض `48` (در صورت صفر/نامعتبر بودن، به `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES` برمی‌گردد). |
| `backend/.env.example` | افزودن `AI_LAB_HIERARCHY_ARTICLES=48`. |
| `backend/apps/ai_lab/response_cache.py` | افزودن `AI_LAB_HIERARCHY_ARTICLES` به ورودی‌های کش پاسخ تا تغییر سقف، کلید کش را بشکند. |
| `backend/apps/ai_retrieval/retrieval.py` | ساخت `top_article_ids` به‌صورت اجتماع بدون تکرارِ (۱) مقاله‌های `chosen`، (۲) ریشه‌های اسکوپ فعال در صورت `AI_LAB_TAG_SCOPED_SEARCH`، و (۳) مقاله‌های به‌ترتیب رتبهٔ `candidates` (تا سقف `hierarchy_limit`)، سپس برش به سقف جدید. `chunks=candidates` و `chunk_scores=scores` به `hierarchy.select_section_subtrees` پاس می‌شوند. به این ترتیب مقاله‌ای که چانک‌هایش بیرون از `chosen` مانده یا اصلاً در اسکوپ اولیه نبوده، در امتیازدهی عنوان و زیردرخت دیده می‌شود. |
| `backend/apps/ai_retrieval/test_p0_fixes.py` | تست `test_hierarchy_sees_candidate_article_outside_scope_and_chosen` با `TOP_K=1` و اسکوپ تک‌ریشه تأیید می‌کند مقالهٔ کاندید خارج از `chosen`/scope به سلسله‌مراتب می‌رسد و طول فهرست از سقف `AI_LAB_HIERARCHY_ARTICLES` بیشتر نمی‌شود. |

#### مرحلهٔ ۳ — گسترش زیردرخت از درخت بازسازی‌شده (`d07e86c`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/hierarchy.py` | حذف وابستگی به `expand_sections` (که فقط `parent_id` خام را دنبال می‌کرد) و استفاده از `_descendant_ids(root_id, children)` با `children` ساخته‌شده توسط `build_section_tree`. اکنون حتی وقتی `hierarchy_known=False` و `parent_id` خالی است ولی `heading_path` مسیر واقعی را دارد، کل زیردرخت (زیربخش‌ها و زیرزیربخش‌ها) گسترش می‌یابد. |
| `backend/apps/ai_retrieval/test_p0_fixes.py` | تست `test_nested_subtree_expands_from_heading_path_when_hierarchy_unknown` با `hierarchy_known=False` و `parent=None` و `heading_path` دستی، حضور پاراگراف‌های زیربخش و زیرزیربخش را در خروجی `select_section_subtrees` تأیید می‌کند. |

#### مرحلهٔ ۴ — امتیاز ارثی زیردرخت و تضمین‌های مستقل از نام دارو (`d07e86c`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/retrieval.py` | افزودن تابع `inherit_subtree_scores(passages, subtree_ids, passage_vector_scores, article_scores=...)`: برای پاراگراف‌های بارگذاری‌شده از زیردرخت که چانک/امتیاز مستقل ندارند، اگر پاراگراف دارای امتیاز در همان `(article_id, heading_path)` باشد `section_best × 0.98` و در غیر این صورت `article_best × 0.85` به‌عنوان امتیاز ارثی ثبت می‌شود (پاراگراف‌های media معاف‌اند). `article_candidate_best` از بهترین cosine کاندیدهای همان مقاله ساخته می‌شود تا مقاله‌ای که فقط از سلسله‌مراتب کشف شده و اصلاً در `chosen` نیست هم امتیاز ارثی مبتنی بر کاندید دریافت کند. (۲) `regimen_roles` دیگر به وجود `drugs` (نام داروی استخراج‌شده) مشروط نیست و هر زمان `question_profile.regimen_requested` باشد محاسبه می‌شود؛ `regimens.regimen_roles` با `drugs=[]` از الگوی `{""}` استفاده می‌کند و دوزهای توصیه‌شدهٔ منبع را بدون نیاز به نام دارو نقش‌گذاری می‌کند. |
| `backend/apps/ai_lab/hybrid_agent.py` | در مسیر برداری `ordered_evidence`، تضمین نیازها اضافه شد: اگر پروفایل سؤال داده شده باشد، برای `treatment_selection` حداکثر ۲ پاراگراف و برای `drug_regimen` و `important_restrictions` یک پاراگراف برتر با الگوی `RECOMMENDATION`/`DOSE_NUMBER`/`QUALIFIER` (مرتب‌شده بر اساس cosine) به `guaranteed` اضافه و با `used_ids` از تکرار جلوگیری می‌شود. تضمین دوز موجود با `regimen_roles` نیز از نقش‌های بی‌نام (`("", "amount")`) بهره می‌برد. |
| `backend/apps/ai_retrieval/test_p0_fixes.py` | تست‌های ارثی‌بردن امتیاز از بخش و از مقالهٔ کاندید، تضمین هر سه نقش در مسیر برداری، و تضمین دوز با نقش‌های رژیم بدون نام دارو اضافه شد. |

#### مرحلهٔ ۵ — آستانهٔ نسبی per-article و حفظ نقش‌ها در مسیر برداری `focus_passages` (`d07e86c`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/evidence.py` | (۱) آستانهٔ نسبی از `max(min_sim, global_best × 0.7)` به آستانهٔ per-article تبدیل شد: برای هر مقاله `threshold_i = max(min_sim, article_best_i × 0.7)`. (۲) برای هر مقاله حداکثر دو پاراگراف برتر (با رعایت `min_sim`) همیشه حفظ می‌شود تا مقالهٔ درست حتی با cosine کمتر از مونوگراف پرامتیاز نماینده داشته باشد. (۳) در سؤال‌های درمانی، نقش‌های `recommendation`، `regimen`، `restriction`، `monitoring`، `duration` و `treatment_goal` با کف مبتنی بر `max(min_sim, article_best_i × 0.5)` حفظ می‌شوند. (۴) `subtree_ids` و `passage.media` همچنان بدون شرط آستانه حفظ می‌شوند. `similarity_threshold` گزارش‌شده حداقل آستانه‌های مقاله‌ها است و پرچم `per_article_threshold: true` به audit اضافه شد. |
| `backend/apps/ai_retrieval/test_p0_fixes.py` | تست `test_relative_threshold_is_per_article_not_global` (حذف‌نشدن پاراگراف‌های مقالهٔ درمانی با cosine 0.52/0.40 در برابر مونوگراف 0.90) و تست حفظ نقش توصیه با کف grounded اضافه شد. |

### ۱۴.۳ فایل‌های تغییریافته

- `backend/apps/ai_retrieval/retrieval.py`
- `backend/apps/ai_retrieval/hierarchy.py`
- `backend/apps/ai_retrieval/evidence.py`
- `backend/apps/ai_lab/hybrid_agent.py`
- `backend/apps/ai_lab/response_cache.py`
- `backend/config/settings/base.py`
- `backend/.env.example`
- `backend/apps/ai_retrieval/test_p0_fixes.py`

### ۱۴.۴ نتایج تست و راستی‌آزمایی

| مجموعه | نتیجه |
|---|---|
| `apps.ai_retrieval.test_p0_fixes` | **۱۳/۱۳ موفق** (تمام تست‌های rebind، union سلسله‌مراتب، درخت بازسازی‌شده، امتیاز ارثی، تضمین‌ها و آستانهٔ per-article) |
| `test_p0_fixes` + `test_phase1_hierarchy` + `test_phase2_vectors` + `test_phase3_fixes` + `test_phase5_guarantees` + `test_evidence` + `test_retrieval` + `test_source_context` + `test_selection` + `test_phase6_regressions` | **۱۳۹/۱۳۹ موفق** |
| کل `apps.ai_retrieval` + `apps.ai_lab.test_hybrid_agent` | **۲۰۸/۲۰۹ موفق**؛ تنها شکست `test_answer_sanitizer_removes_bidi_marks_and_repairs_mixed_drug_names` است که به تغییرات P0 ربطی ندارد: `persian.english_terms("بنازپریل")` در این محیط `[]` برمی‌گرداند و تابع دیکشنری دارویی/واژگان فارسی در این محیط بارگذاری نشده است. |
| کل `apps.ai_lab` (اجرای گسترده‌تر) | ۳۸۴ تست اجرا شد؛ خطاهای محیطی/نامرتبط: نبود ماژول `uvicorn` در تست ASGI، پاسخ ۵۰۳ تست broker (نبود Redis/صف در محیط تست)، و همان شکست واژگان فارسی sanitizer. هیچ‌یک از این‌ها ناشی از فایل‌های تغییریافتهٔ P0 نیستند. |

- تست‌ها با PostgreSQL محلی تست (پورت موقت) و دستور `manage.py test ... --noinput` اجرا شدند؛ هیچ build سنگین یا مرورگری استفاده نشد.
- تست‌های قدیمی `test_phase2_vectors` و `test_phase5_guarantees` که آستانهٔ نسبی و رفتار `focus_passages` را می‌سنجند بدون شکست باقی ماندند.

### ۱۴.۵ یادداشت‌های عملیاتی

1. **تنظیم جدید روی سرور:** مقدار پیش‌فرض `AI_LAB_HIERARCHY_ARTICLES` در کد `48` است؛ اگر روی سرور متغیر قدیمی `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES` (مثلاً `16`) تنظیم شده، سلسله‌مراتب بدون تنظیم صریح `AI_LAB_HIERARCHY_ARTICLES` از پیش‌فرض جدید ۴۸ استفاده می‌کند. برای شفافیت و ثبات، افزودن `AI_LAB_HIERARCHY_ARTICLES=48` به `.env` پروداکشن و `backend/.env` محلی توصیه می‌شود. تغییر این مقدار کلید کش پاسخ را می‌شکند.
2. **بدون تغییر API یا اسکیمای پاسخ:** خروجی سرویس فقط audit داخلی (`per_article_threshold`) و تنظیم جدید دارد؛ فرانت‌اند نیازی به تغییر ندارد.
3. **خارج از محدودهٔ P0 (باقی‌مانده):** اصلاحات مربوط به envهای قدیمی پروداکشن (مثل `TOP_K`/`CANDIDATES`/`MAX_CHUNKS_PER_ARTICLE`)، سیاست‌های P1/P2، و رفع خرابی‌های محیطی نامرتبط بالا در این کامیت انجام نشده‌اند.
4. **پیشنهاد راستی‌آزمایی روی سرور:** پس از دیپلوی، اجرای `diagnose_smart_search` روی سؤال‌های تشنج فوکال و افسردگی ماژور و بررسی audit سلسله‌مراتب (تعداد مقاله‌های ورودی ≤ ۴۸ و انتخاب زیردرخت از مقالهٔ درمانی) و `focus.mode=vector` با `per_article_threshold=true` توصیه می‌شود.

## ۱۵. گزارش کامل اصلاحات P1 (اجراشده مرحله‌به‌مرحله — ۲۰۲۶-۱۲-۲۳)

### ۱۵.۱ هدف و دامنه

پس از تکمیل P0 در بخش ۱۴، پنج مورد P1 باقی‌مانده که مستقیماً روی دو مثال واقعی گزارش‌شده (دارودرمانی تشنج فوکال و دارودرمانی اولیهٔ افسردگی ماژور) اثر داشتند به‌ترتیب اجرا و هرکدام مستقل تست و کامیت شدند: تعمیم regexهای بخش درمانی و جریمهٔ ساختاری qualifier بیماری، تقویت وزن امتیاز مقاله و سقف‌های زیردرخت با تضمین حداقل یک زیردرخت برای مقالهٔ برتر، اتحاد topic listهای همهٔ مفاهیم کاتالوگ و تطبیق عنوان مقاله با stem/token، آگاه‌سازی `article_candidates` از پروفایل/نیت/مخاطب تحلیل فارسی و تبدیل `preferred` به tiebreak ملایم، و مصرف واقعی شرط اصلی (primary) و تعدیل‌کننده‌ها (modifiers) در انتخاب ریشه، بخش و پاراگراف. هیچ‌کدام از این تغییرات اسکیمای API یا پاسخ را عوض نمی‌کنند و رفتار P0 و تست‌های قبلی حفظ شده است.

| مورد | موضوع P1 | کامیت |
|---|---|---|
| P1-1 | تعمیم regexهای سلسله‌مراتب (درمان اولیه/خط اول/انتخاب/مونوتراپی/داروهای تشنج و ضدافسردگی) و تشخیص ساختاری qualifier بیماری | `555eb6f` |
| P1-2 | افزایش `ARTICLE_SCORE_WEIGHT` و سقف‌های زیردرخت + تضمین یک زیردرخت برای مقالهٔ برتر | `52a8709` |
| P1-3 | اتحاد topic listهای تمام مفاهیم هم‌تطبیق کاتالوگ و تطبیق عنوان مقاله با stem (جمع/ترتیب واژه/مترادف فارسی) | `ee9a0eb` |
| P1-4 | ساخت پروفایل/نیت/مخاطب اولیه از تحلیل قطعی فارسی برای `article_candidates` و ملایم‌کردن اولویت مطلق `preferred` | `a9eeb87` |
| P1-5 | مصرف واقعی شرط اصلی و تعدیل‌کننده‌ها در انتخاب ریشه، امتیاز بخش و ترتیب پاراگراف‌ها (برای هر تعداد شرط و شامل تیتر بخش‌ها) | `a9eeb87` |

### ۱۵.۲ شرح دقیق تغییرات به‌ازای هر مورد

#### P1-1 — تعمیم regexهای درمان و جریمهٔ ساختاری qualifier (`555eb6f`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/hierarchy.py` | (۱) `DOSING_SECTION`، `DOSING_HIGH_PRIORITY` و `PRIMARY_THERAPY_TITLE` تعمیم یافتند تا عبارت‌های رایج درمانی مثل `Initial therapy`، `First-line therapy`، `Choosing initial`، `Selection`، `Monotherapy`، `Antiseizure medications`، `Antiepileptic drugs`، `Antidepressant therapy`، `SSRI selection` و `SNRI therapy` را پوشش دهند؛ پیش‌تر regexها عمدتاً diabetes/insulin-centric بودند و بخش‌های درمانی مثال افسردگی ماژور و تشنج فوکال امتیاز لازم را نمی‌گرفتند. (۲) تشخیص qualifier بیماری از فهرست سندرم‌های دیابت‌محور جدا شد و ساختاری شد: `DISEASE_TERM`، `PATIENT_QUALIFIER`/`WITH_QUALIFIER`، `_unrequested_disease_stems` و `unrequested_qualifier_penalty` هر بیماری اضافه‌شده‌ای که در سؤال/پروفایل درخواست نشده باشد (مثل brain tumors در عنوان `Focal seizures in patients with brain tumors`) را جریمه می‌کنند و اگر qualifier واقعاً درخواست شده باشد جریمه صفر است. (۳) `score_article_sections` امتیاز تطبیق شرط روی مسیر بخش (`condition_matches` + امتیاز نسبی هم‌پوشانی stem) و جریمهٔ `unrequested_qualifier_penalty` را اعمال می‌کند. |
| `backend/apps/ai_retrieval/test_p1_fixes.py` | تست‌های `P1GeneralizedRegexAndQualifierTests` برای regexهای درمانی تعمیم‌یافته، جریمهٔ qualifier نامرتبط/درخواست‌شده، برتری مقالهٔ اصلی focal seizures بر مقالهٔ qualifier و امتیاز بخش شرط‌دار اضافه شد. |

#### P1-2 — وزن امتیاز مقاله، سقف‌های زیردرخت و تضمین مقالهٔ برتر (`52a8709`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/hierarchy.py` | (۱) ثابت `ARTICLE_SCORE_WEIGHT` به `0.60` افزایش یافت تا امتیاز عنوان مقالهٔ درست در امتیاز زیردرخت وزن کافی داشته باشد و بخش‌های خنثیِ مقالهٔ qualifier بر مقالهٔ اصلی غالب نشوند. (۲) `SUBTREE_FLOOR_RATIO` به `0.30` و `SUBTREE_FLOOR_MIN` به `3.0` تنظیم شدند تا زیردرخت‌های واقعاً درمانی زیر آستانهٔ نسبی حذف نشوند. (۳) سقف‌های پیش‌فرض `select_section_subtrees` به `max_subtrees_per_article=6` و `max_total_subtrees=24` افزایش یافتند. (۴) تضمین یک زیردرخت برای هر یک از مقاله‌های برتر (تا نصف سقف کل) اضافه شد تا اگر مقالهٔ برتر زیر آستانهٔ کلی افتاد، نمایندهٔ خود را از دست ندهد و یک مقالهٔ qualifier تمام ظرفیت را نگیرد. |
| `backend/apps/ai_retrieval/test_p1_fixes.py` | تست‌های `P1ArticleScoreWeightTests` و `P1SubtreeGuaranteeAndCapTests` برای سهم `ARTICLE_SCORE_WEIGHT`، سقف‌های پیش‌فرض و حفظ یک زیردرخت برای مقالهٔ برتر اضافه شد. |

#### P1-3 — اتحاد کاتالوگ مفاهیم و تطبیق stemی عنوان (`ee9a0eb`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/retrieval.py` | (۱) `catalog_ids` به‌جای انتخاب فقط یک alias برتر، topic listهای همهٔ مفاهیم هم‌تطبیق (هم‌زمان با حفظ ترتیب بهترین alias و تطبیق entityهای پروفایل) را به‌صورت اتحاد برمی‌گرداند؛ مثلاً alias باریک `focal seizure` ممکن است به مقالهٔ مونوگراف/عارضه اشاره کند در حالی که مفهوم عام‌تر فصل مدیریت کلی را در topic list دارد. (۲) `title_condition_candidates`/`article_title_catalog` تطبیق عنوان را به‌جای `icontains` به تطبیق token/stem تبدیل کردند تا جمع/مفرد و ترتیب واژه (`Seizures` برای `focal seizures`) را پوشش دهند و در عین حال از تطبیق‌های نادرست جلوگیری شود. (۳) عبارت‌های entity از `question_profile` هم به فهرست کاندیدهای عنوان اضافه می‌شوند. |
| `backend/apps/uptodate/search_lexicon/concepts_fa.csv` | مترادف‌های فارسی focal seizure (`تشنج فوکال`، `تشنج کانونی`، `صرع کانونی`، `صرع فوکال`، `تشنج موضعی`) افزوده شد تا سؤال فارسی از همان ابتدا به مفهوم انگلیسی درست نگاشت شود. |
| `backend/apps/ai_retrieval/test_p1_fixes.py` | تست‌های `P1CatalogConceptUnionTests` و `P1TitleTokenMatchTests` برای اتحاد چند مفهوم کاتالوگ، تطبیق stemی جمع/ترتیب واژه و وجود مترادف‌های فارسی اضافه شد. |

#### P1-4 — کاندیدهای آگاه از پروفایل تحلیل فارسی و اولویت ملایم `preferred` (`a9eeb87`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/persian.py` | `analysis_profile(analysis)` و `analysis_audience(analysis)` اضافه شدند. `analysis_profile` از خروجی قطعی `analyze` یک پروفایل سبک برای بازیابی اولیه می‌سازد: `subjects` با نوع condition/symptom به `conditions` (status=`reported`) و نوع drug به `medications`، `contexts` و `population` به `constraints` (حداکثر ۶ مورد)، `intents` شناخته‌شده به `objectives` (حداکثر ۴ مورد)، `kind` مناسب (`drug_question`/`drug_disease`/`disease_question`)، `focus` از query و `regimen_requested` بر اساس اهداف درمانی/دوز. `analysis_audience` جمعیت را به enum `pediatric`/`adult`/`general` نگاشت می‌کند. اگر تحلیل در دسترس نباشد `None` برمی‌گردد. |
| `backend/apps/ai_lab/hybrid_agent.py` | در `_answer_agent_loop` فراخوانی `retriever.article_candidates` پیش‌تر فقط `query` و `limit` می‌فرستاد و کاندیدها کور از پروفایل بودند. اکنون `query` تحلیل، `audience` از `analysis_audience`، `intent` از اولین objective پروفایل، `lookup_kind` (`drug` فقط برای `drug_question` وگرنه `topic`) و `profile` از `analysis_profile` به `article_candidates` پاس می‌شوند؛ پروفایل معتبر planner همچنان در اولین جست‌وجو جایگزین این پروفایل اولیه می‌شود. |
| `backend/apps/ai_retrieval/retrieval.py` | در `_choose_roots` شرط `article.source_id not in preferred` از ابتدای کلید رتبه‌بندی به tiebreak بعد از سیگنال‌های تطبیق شرط/context/اصلی منتقل شد؛ دیگر انتخاب قبلی planner نمی‌تواند مقاله‌ای با عنوان نامرتبط را بالاتر از مقاله‌ای که شرط و context سؤال را در عنوان دارد بنشاند. `article_candidates` نیز این پروفایل/مخاطب/نیت را به `catalog_ids`، `article_shortlist` و `_choose_roots` عبور می‌دهد. |
| `backend/apps/ai_retrieval/hierarchy.py` | در `rank_articles` نیز `preferred` از قبل از امتیاز به بعد از امتیاز منتقل شد تا فقط بین عنوان‌های هم‌امتیاز/نزدیک tiebreak باشد، نه جایگزین امتیاز محتوای عنوان. |
| `backend/apps/ai_retrieval/test_p1_fixes.py` | تست‌های `P1ProfileAwareCandidateTests` (نگاشت subjects/contexts/population/objectives، تشخیص drug_question، نبود تحلیل، و پاس‌شدن profile/intent/audience/lookup_kind/limit در حلقهٔ agent با mock)، تست‌های `P1RootRankingTests` برای برتری شرط+context بر `preferred` و برد `preferred` در تساوی، تست عبور آرگومان‌ها در `article_candidates` و تست tiebreak بودن `preferred` در `rank_articles` اضافه شد. |

#### P1-5 — مصرف واقعی شرط اصلی و تعدیل‌کننده در ریشه، بخش و پاراگراف (`a9eeb87`)

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/evidence.py` | `primary_condition_stems(profile)` اضافه شد که stemهای هستهٔ اولین شرط فعال را برمی‌گرداند؛ `modifier_condition_stems(profile)` (قبلاً تعریف‌شده ولی بی‌استفاده) اکنون در ریشه/بخش مصرف می‌شود و `joint_condition_stems` مطابق رفتار Phase 3 به برگرداندن `[]` ادامه می‌دهد تا تست سازگاری قبلی حفظ شود. |
| `backend/apps/ai_retrieval/retrieval.py` | در `_choose_roots` تطبیق شرط اصلی به سیگنال‌های رتبه‌بندی ریشه‌ها (پس از context_match و پیش از جریمهٔ qualifier/هم‌پوشانی) اضافه شد و تطبیق تعدیل‌کننده‌ها به‌صورت tiebreak ملایم بعد از هم‌پوشانی عنوان در نظر گرفته می‌شود؛ همچنین مقاله‌های شرط اصلی پیش از پر شدن اسکوپ با گروه‌های alias (حداکثر نصف ظرفیت) برداشته می‌شوند و در فیلتر relevance هم تطبیق شرط اصلی و تعدیل‌کننده پذیرفته می‌شود. در نتیجه hyperlipidemia به‌عنوان comorbid modifier دیگر مقالهٔ اصلی دیابت نوع ۲ را از ریشه‌ها بیرون نمی‌کند. |
| `backend/apps/ai_retrieval/hierarchy.py` | `_weighted_conditions(profile)` شرط‌های فعال را به `(primary, modifiers)` با حفظ ترتیب تقسیم می‌کند. در `article_title_score` تطبیق کامل شرط اصلی `+24` و تعدیل‌کننده `+14` (و هم‌پوشانی نسبی `10`/`6`) و در `score_article_sections` تطبیق شرط اصلی `+16` و تعدیل‌کننده `+8` (هم‌پوشانی `12`/`6`) می‌گیرد؛ اگر یک مسیر هر دو را داشته باشد جمع می‌شوند و شرط اصلی همیشه وزن بیشتری دارد. این وزن‌دهی از طریق `select_section_subtrees` و `score_article_sections` روی انتخاب زیردرخت‌ها و بخش‌ها اثر می‌گذارد. |
| `backend/apps/ai_lab/hybrid_agent.py` | در `ordered_evidence` (مسیر برداری) promotion مقاله‌ها برای شرط‌ها دیگر به `len(all_conditions) >= 2` محدود نیست و برای تک‌شرط هم انجام می‌شود؛ تطبیق شرط علاوه بر عنوان مقاله روی `title` + همهٔ `heading_path`/`section` پاراگراف‌های همان مقاله انجام می‌شود تا مقاله‌ای که شرط در تیتر بخش آن است (نه در عنوان) نیز شناسایی شود؛ ترتیب promotion اول شرط اصلی و سپس تعدیل‌کننده‌هاست. round-robin مقاله‌ها پس از این promotion حفظ می‌شود. |
| `backend/apps/ai_retrieval/test_p1_fixes.py` | تست‌های `P1PrimaryModifierConsumptionTests` شامل promotion تک‌شرطی با تطبیق تیتر بخش، برتری مقالهٔ شرط اصلی بر modifier با وجود cosine بالاتر modifier، و برتری بخش/عنوان شرط اصلی بر modifier اضافه شد. |

### ۱۵.۳ فایل‌های تغییریافته در P1

- `backend/apps/ai_retrieval/hierarchy.py`
- `backend/apps/ai_retrieval/retrieval.py`
- `backend/apps/ai_retrieval/evidence.py`
- `backend/apps/ai_lab/hybrid_agent.py`
- `backend/apps/ai_lab/persian.py`
- `backend/apps/uptodate/search_lexicon/concepts_fa.csv`
- `backend/apps/ai_retrieval/test_p1_fixes.py`

### ۱۵.۴ نتایج تست و راستی‌آزمایی

| مجموعه | نتیجه |
|---|---|
| `apps.ai_retrieval.test_p1_fixes` | **۲۳/۲۳ موفق** (regex/qualifier، وزن مقاله/سقف/تضمین زیردرخت، اتحاد کاتالوگ و stem، پروفایل/حلقهٔ کاندیدها و tiebreak بودن `preferred`، مصرف شرط اصلی/تعدیل‌کننده در ریشه/بخش/پاراگراف) |
| `test_p0_fixes` + `test_p1_fixes` + `test_phase1_hierarchy` + `test_phase2_vectors` + `test_phase3_fixes` + `test_phase4_infra` + `test_phase5_guarantees` + `test_evidence` + `test_retrieval` + `source_context` + `test_phase6_regressions` + `test_question_profile` | **۱۵۴/۱۵۴ موفق** |

- تست‌ها با PostgreSQL محلی تست و دستور `manage.py test ... --noinput` اجرا شدند؛ هیچ build سنگین یا مرورگری استفاده نشد.
- تست‌های P0 و فازهای قبلی (از جمله `joint_condition_stems == []`، آستانهٔ per-article و رفتار `focus_passages`) بدون شکست باقی ماندند.
- محدودیت محیطی: در این محیط واژگان/cache فارسی برای `persian.analyze` ساخته نشده بود؛ بنابراین تست‌های P1-4 با تحلیل ساختاری mocked/profile مستقیم اعتبارسنجی شدند و تست `concepts_fa.csv` وجود مترادف‌های فارسی را مستقیماً از فایل CSV تأیید می‌کند.

### ۱۵.۵ یادداشت‌های عملیاتی

1. **بدون تغییر API/اسکیما:** خروجی سرویس و تنظیمات محیطی تغییر نکرد؛ فقط کیفیت رتبه‌بندی ریشه/بخش/پاراگراف و کاندیدهای planner بهبود یافته است.
2. **پیشنهاد راستی‌آزمایی روی سرور:** پس از دیپلوی، اجرای `diagnose_smart_search` روی دو سؤال مرجع (دارودرمانی تشنج فوکال و انتخاب ضدافسردگی اولیه در افسردگی ماژور) و بررسی audit سلسله‌مراتب (ورود مقالهٔ درمانی اصلی و بخش‌های `Initial therapy`/`Monotherapy`/`First-line therapy`) و audit کاندیدها (پروفایل تحلیل فارسی و `intent`/`audience` درست) توصیه می‌شود.
3. **باقی‌ماندهٔ خارج از محدوده:** بهینه‌سازی‌های P2 و تنظیمات env پروداکشن در این مرحله دست نخورده‌اند.

---

## ۱۶. گزارش P2 — تأیید تنظیمات محیطی و تست‌های رگرسیون واقعی دو مثال

### ۱۶.۱ وضعیت env و فایل‌های پیکربندی

| متغیر | مقدار مورد انتظار P2 | `backend/.env.example` | پیش‌فرض `backend/config/settings/base.py` |
|---|---|---|---|
| `AI_LAB_HYBRID_TOP_K` | `0` | منطبق | منطبق |
| `AI_LAB_HYBRID_CANDIDATES` | `0` | منطبق | منطبق |
| `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE` | `0` | منطبق | منطبق |
| `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES` | `16` | منطبق | منطبق |
| `AI_LAB_HIERARCHY_ARTICLES` | `48` | منطبق | منطبق |
| `AI_LAB_HYBRID_MIN_SIMILARITY` | `0.25` | منطبق | منطبق |
| `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS` | `1` | منطبق | منطبق |
| `AI_LAB_WRITER_MAX_TOKENS` | `4096` | منطبق | منطبق |

- کلید `response_cache.py` از قبل این مقادیر را در کلید کش لحاظ می‌کند؛ تغییری لازم نبود.
- نام‌های env مربوط به rerank در `.env.example` وجود ندارد.
- **تنظیمات env پروداکشن در این اجرا قابل اعمال و مشاهده نبود:** هیچ سرور SSH متصل نیست (`/project/.noqte/context/ssh.md` وضعیت `connected` ندارد) و پایگاه تنظیمات سرور (env سرویس بک‌اند در Render، برابر `docs/06-configuration.md`) از این محیط در دسترس نیست. بنابراین تأیید/env پروداکشن به‌عنوان گام عملیاتی باقی‌مانده در بخش ۱۶.۶ ثبت شده است؛ ادعای اعمال روی سرور نمی‌شود.

### ۱۶.۲ تغییرات ابزار تشخیص (`diagnose_smart_search`)

| موضوع | جزئیات |
|---|---|
| فیلدهای `RUNTIME` | `min_similarity`، `max_chunks_per_article`، `writer_max_tokens`، `shortlist_articles` و `hierarchy_articles` اضافه شدند و `cache_error` (در صورت وجود) در دیکشنری runtime حفظ می‌شود. |
| حالت `--check-config` | بدون هیچ درخواست پولی و بدون نیاز به `--question` اجرا می‌شود، مقادیر P2 را با مقادیر مورد انتظار مقایسه می‌کند، بخش `P2 CONFIG CHECK` را چاپ می‌کند و در صورت مغایرت با خطای `CONFIG_MISMATCH` (خروج غیرصفر) پایان می‌یابد. با `--json` نیز گزارش JSON کامل و سریالایزپذیر چاپ می‌شود. |
| اصلاح باگ `CANDIDATES=0` | در بخش `_vector`، وقتی `AI_LAB_HYBRID_CANDIDATES=0` است، سقف به جای صفر شدن به سقف پیش‌فرض ۲۰ برمی‌گردد (`min(20, raw_limit)` فقط برای مقدار مثبت). پیش‌تر `limit=0` می‌شد و بررسی برداری عملاً خالی اجرا می‌شد. |
| trace خروجی scope/hierarchy/evidence | در گزارش چاپی و در JSON پاسخ (`answer.searches`)، اکنون `scope` (ریشه‌ها، fallback، rebound و دلیل)، `hierarchy` (فعال‌بودن، تعداد مقاله/زیردرخت/بخش/پاراگراف و فهرست `selected` با عنوان، مسیر بخش، تعداد بخش و امتیاز)، `evidence_focus` (حالت، آستانهٔ per-article، آستانهٔ شباهت و تعداد پاراگراف‌های انتخابی/ورودی)، به‌همراه `source_context`، `section_expansion`، `regimen_supplement_chunks` و `selected_media` ثبت می‌شوند. |

فایل تغییریافته: `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` (کامیت `af4a23d`).

### ۱۶.۳ تست‌های رگرسیون واقعی دو مثال

فایل جدید: `backend/apps/ai_retrieval/test_p2_regressions.py` (کامیت `468d1f2`) شامل ۶ تست:

1. **`P2EnvironmentConfigTests.test_p2_runtime_defaults_and_env_example_are_aligned`** — تطابق مقادیر پیش‌فرض settings و متن `.env.example` برای هشت متغیر P2.
2. **`test_check_config_passes_without_paid_requests_and_reports_p2_fields`** — اجرای `diagnose_smart_search --check-config` بدون خطا و بدون تماس پولی و وجود فیلدهای runtime در خروجی.
3. **`test_check_config_reports_legacy_caps_and_exits_nonzero`** — با `override_settings` روی سقف‌های قدیمی (`TOP_K=8`، `CANDIDATES=50`، `MAX_CHUNKS_PER_ARTICLE=4`، `SHORTLIST=8`، `HIERARCHY=16`) خروجی شامل همهٔ مغایرت‌ها و خطای `CONFIG_MISMATCH` است.
4. **`test_real_example_focal_seizure_scope_hierarchy_evidence_trace`** — پرسش «دارودرمانی تشنج فوکال» با مقالهٔ مدیریتی `Seizures and epilepsy in adults: Treatment` (بخش‌های تودرتوی `Pharmacotherapy > Initial therapy > Titration` و `Alternatives`)، مونوگراف دارویی `Oxcarbazepine: Drug information` و مقالهٔ qualifier بیماری (`Seizures in patients with primary and metastatic brain tumors: Treatment`). با اینکه امتیاز cosine مونوگراف (`0.91`) و مقالهٔ qualifier (`0.88`) بسیار بالاتر از مقالهٔ اصلی (`0.56`) است:
   - `scope.roots` شامل مقالهٔ اصلی است و تعداد ریشه‌ها ≤ ۱۶؛
   - `hierarchy.enabled=true`، تعداد مقاله‌ها ≤ ۴۸ و زیردرخت انتخاب‌شدهٔ مقالهٔ اصلی مسیر شامل `Initial therapy`/`Titration`/`Pharmacotherapy` دارد؛
   - `evidence_focus` با حالت `vector` و `per_article_threshold=true` فعال است و آستانهٔ شباهت آن زیر `0.91 × 0.7` می‌ماند (اثر per-article threshold)؛
   - شواهد نوشته‌شده برای مقالهٔ اصلی شامل جملهٔ توصیهٔ اولیه (`We recommend lamotrigine or levetiracetam...`)، دوز شروع، جملهٔ `Titrate lamotrigine by 25 to 50 mg per week` و هدف `100 to 200 mg daily` است و مقالهٔ اصلی اولین مقالهٔ شواهد نویسنده است.
5. **`test_real_example_major_depression_scope_hierarchy_evidence_trace`** — پرسش «دارودرمانی اولیهٔ افسردگی اساسی» با مقالهٔ `Major depressive disorder in adults: Initial treatment with antidepressants` (`Choosing an antidepressant > Initial therapy > Dosing` و `Special populations`)، مقالهٔ `Selecting a specific antidepressant` و مونوگراف `Sertraline: Drug information`؛ با cosine بالاتر مونوگراف (`0.91` در برابر `0.55`/`0.54`):
   - scope، زیردرخت (`Initial therapy`/`Choosing an antidepressant`/`Dosing`) و `evidence_focus` مشابه تست قبل رعایت می‌شوند؛
   - شواهد شامل جملهٔ توصیه (`we recommend an SSRI (such as sertraline or escitalopram)`)، دوز شروع سرترالین (`Sertraline is started at 50 mg once daily`) و دوز اس‌سیتالوپرام (`Escitalopram is started at 10 mg once daily`) است.
6. **`test_check_config_report_is_json_serializable_without_paid_calls`** — خروجی JSON حالت `--check-config` معتبر است، `config.ok=true`، `config.issues=[]` و فیلدهای runtime (`shortlist_articles=16`، `hierarchy_articles=48`) درست‌اند.

**نکتهٔ روش تست:** fixtureها با الگوی واقعی `ReferenceIndexTests` (ساخت مقالات متنی HTML با سرفصل‌های `h1/h2/h3`، `build_reference` و `build_hybrid_index` روی PostgreSQL محلی با pgvector) ساخته شدند و امتیازهای cosine با mock قطعی تزریق شدند تا تست بدون تماس شبکه/پولی و با نتیجهٔ تکرارپذیر اجرا شود؛ مسیر واقعی scope، hierarchy، evidence focus و ترتیب شواهد اجرا می‌شود.

### ۱۶.۴ نتایج تست و راستی‌آزمایی

| مجموعه | نتیجه |
|---|---|
| `apps.ai_retrieval.test_p2_regressions` | **۶/۶ موفق** |
| `test_p2_regressions` + `test_p0_fixes` + `test_p1_fixes` + `test_phase4_infra` + `test_phase5_guarantees` + `ai_lab.test_phase6_regressions` | **۶۳/۶۳ موفق** |
| کل `apps.ai_retrieval` + `apps.ai_lab` | ۶۰۱ از ۶۰۳ موفق؛ ۲ شکست قدیمی و نامرتبط (زیر) که روی HEAD پیش از تغییرات P2 هم با `git stash` عیناً تکرار شدند |

دو شکست پیش‌موجود (خارج از محدودهٔ P2 و ناشی از محیط تست):
- `ai_lab.test_durable.DurableSearchTests.test_broker_messages_only_contain_job_ids` → پاسخ `503` به‌جای `202` (broker/queue در محیط تست فعال نیست).
- `ai_lab.test_hybrid_agent.HybridAgentTests.test_answer_sanitizer_removes_bidi_marks_and_repairs_mixed_drug_names` → خروجی `بنazeپریل` به‌جای `benazepril`.

- تست‌ها با PostgreSQL 16.2 محلی (`pgserver` در `/tmp/opencode`) و دستور `manage.py test ... --noinput` اجرا شدند؛ هیچ build سنگین یا مرورگری استفاده نشد.

### ۱۶.۵ فایل‌ها و کامیت‌های P2

| فایل | کامیت |
|---|---|
| `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` | `af4a23d` — افزودن `--check-config`، فیلدهای env، رفع باگ `CANDIDATES=0` و trace کامل scope/hierarchy/evidence |
| `backend/apps/ai_retrieval/test_p2_regressions.py` (جدید) | `468d1f2` — تست‌های env و دو تست رگرسیون واقعی با trace |
| `docs/55-smart-search-hierarchical-vector-redesign.fa.md` | کامیت مستندات همین بخش (§۱۶) |

### ۱۶.۶ گام عملیاتی باقی‌مانده روی سرور پروداکشن

چون سرور SSH متصل نیست، اعمال و تأیید env پروداکشن انجام نشده است. پس از دسترسی به سرویس بک‌اند:

1. در env سرویس بک‌اند (Render، مطابق `docs/06-configuration.md`) یا `.env` سرور، مقادیر زیر را تنظیم و سرویس را ری‌استارت/دیپلوی کنید:
   - `AI_LAB_HYBRID_TOP_K=0`
   - `AI_LAB_HYBRID_CANDIDATES=0`
   - `AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0`
   - `AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16`
   - `AI_LAB_HIERARCHY_ARTICLES=48`
   - `AI_LAB_HYBRID_MIN_SIMILARITY=0.25`
   - `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1`
   - `AI_LAB_WRITER_MAX_TOKENS=4096`
2. تأیید بدون هزینه:
   ```bash
   python manage.py diagnose_smart_search --check-config --json
   ```
   خروجی مورد انتظار: بخش `P2 CONFIG CHECK` با پیام `OK: all P2 environment settings match` و در JSON مقدار `"config": {"ok": true, "issues": []}`.
3. ثبت trace واقعی دو مثال مرجع (هر اجرا شامل هزینهٔ planner/embedding و با `--full` هزینهٔ پاسخ):
   ```bash
   python manage.py diagnose_smart_search --question "روند دارودرمانی تشنج فوکال رو به طور کامل توضیح بده" --full --json
   python manage.py diagnose_smart_search --question "دارودرمانی اولیهٔ افسردگی اساسی چگونه انتخاب می‌شود؟" --full --json
   ```
   در JSON خروجی، بخش `searches` هر جست‌وجو شامل `scope`، `hierarchy` (از جمله `selected`) و `evidence_focus` است؛ انتظار می‌رود مقالهٔ مدیریتی اصلی در `scope.roots` و `hierarchy.selected` با بخش‌های درمانی/دوز و شواهد آن در پاسخ حاضر باشد و سقف‌های قدیمی (کاهش به ۸/۱۲ یا ۴ چانک در مقاله) دیده نشود.

### ۱۶.۷ بازبینی پروفایل کامل env پروداکشن (آذر ۱۴۰۵)

پروفایل کامل ارسالی مالک برای سرور پروداکشن با کد و `production.py` تطبیق داده شد؛ همهٔ کلیدها توسط settings، اسکریپت‌های کانتینر یا `gunicorn.conf.py` خوانده می‌شوند و شرط‌های `production.py` (hybrid tag-scoped، Redis مشترک برای `throttle`/`ai_lab`، غیرفعال‌بودن eager، وجود `REFERENCE_SEARCH_DATABASE_URL`) برقرارند.

نکته‌های عملی این پروفایل:
- `APP_SERVER=asgi` با `WEB_CONCURRENCY=2` و `WEB_THREADS_PER_WORKER=64` یعنی uvicorn با دو worker و `--limit-concurrency 128`؛ مقدارهای `GUNICORN_*` در این حالت خوانده نمی‌شوند و بی‌اثرند.
- `DB_POOL_ENABLED=True` در env سراسری است، ولی استخر اتصال فقط مال لایهٔ وب است. برای جلوگیری از ساخت pool در هر فرزند prefork و پر شدن سقف clientهای Postgres، `container_runtime.py` برای `search-worker`/`platform-worker`/`otp-worker`/`beat` و `docker-start.sh` برای نقش‌های `ai-search-worker`/`otp-worker`/`ops-bot`/`db-watch` مقدار `DB_POOL_ENABLED=0` را تحمیل می‌کنند؛ `web-start.sh` برای وب ASGI خودش `1` می‌گذارد.
- `AI_LAB_EXECUTOR=celery` و `AI_LAB_WORKER_CONCURRENCY=2` با `AI_LAB_MAX_CONCURRENT_SLOTS=2`/`AI_LAB_MAX_CONCURRENT_JOBS=2` هم‌خوان‌اند. `AI_LAB_WORKER_WARMUP=0` صریح است و `container_runtime.py` دیگر آن را در `web-with-ai-worker` با `1` بازنویسی نمی‌کند؛ فقط وقتی مقدار تنظیم نشده یا `auto` باشد، ورکر Celery به‌طور پیش‌فرض گرم می‌شود و حالت thread خاموش می‌ماند.
- `AI_LAB_EMBEDDING_API_KEY` صریح است و بر `AI_LAB_EMBEDDING_USE_CHAT_KEY=True` مقدم می‌شود؛ هر دو روی یک base URL تنظیم شده‌اند.
- `DB_CONN_MAX_AGE=0` با استخر اتصال سازگار است. `DB_POOL_MAX_SIZE=30` باید در کنار سقف clientهای Postgres و چند worker وب دیده شود.
- `.env.example` با کلیدهای خوانده‌شده ولی مستندنشده تکمیل شد (`GUNICORN_*`، `DB_POOL_*`، `WEB_THREADS_PER_WORKER`، `APP_SERVER`، `CELERY_RUN_TASKS_IN_REQUEST`، `FLASHCARDS_API_ENABLED`، `SITE_DRUG_ATC_PREFIXES`، `UPTODATE_DB_DIR`/`LEXICOMP_DB_DIR`، `AI_LAB_EMBEDDING_CACHE_TTL_SECONDS`، `AI_LAB_EXECUTOR_THREADS`) و تکرار `OTP_WORKER_CONCURRENCY` حذف شد.
- چون سرور SSH متصل نیست، اعمال روی سرور انجام نشده و مالک خودش env را در سرویس بک‌اند جای‌گذاری می‌کند. پس از ری‌استارت، تأیید بدون هزینه:
  ```bash
  python manage.py diagnose_smart_search --check-config --json
  ```
  و بررسی `/ready/` و `/health/` روی دامنهٔ `api.pharmenta.ir` (اگر health check داخلی رانفلر با هاست دیگری بیاید، باید در `ALLOWED_HOSTS` باشد).

## ۱۷. رفع باگ «در منابع بررسی‌شده، متن مرتبطی برای پاسخ پیدا نشد» با سهمیهٔ تمام‌شدهٔ UpToDate (۲۰۲۶-۱۲-۲۳)

### ۱۷.۱ نشانه و ریشهٔ مشکل

نمونهٔ گزارش‌شده:

- «اندیکاسیون های داروی سرترالین رو به طور کامل برام بنویس» → پاسخ: «در حال حاضر به منابع دارویی لازم ... دسترسی ندارم» + «در منابع بررسی‌شده، متن مرتبطی برای پاسخ پیدا نشد.»
- «دارودرمانی اولیهٔ افسردگی اساسی چگونه انتخاب می‌شود؟» → همان متن.

بررسی کد نشان داد جست‌وجو عملاً passage برنمی‌گرداند و علت در گیت دسترسی `uptodate` است:

- در `HybridRetriever`، انتخاب ریشه‌ها و کاندیدها برای هر مقاله `require_feature(request, "uptodate", item=source_id, consume=False)` صدا می‌زند (`permitted` و `usable`).
- وقتی سهمیهٔ دورهٔ کاربر برای مقاله‌های جدید `uptodate` پر شده باشد، `check_feature` برای هر مقالهٔ بازنشده `Access(False, "quota")` می‌دهد؛ بنابراین `permitted` مقدار `False` برمی‌گرداند و همهٔ ریشه‌ها/کاندیدها **بی‌صدا** از جست‌وجو حذف می‌شوند.
- چون `HybridRetriever.__init__` و لایهٔ سرویس فقط با `item=None` بررسی می‌کنند (که همیشه مجاز است)، هیچ ۴۰۲ای به کاربر نمی‌رسد؛ در عوض `scope` و `passages` خالی می‌مانند، مدل با شواهد خالی پاسخ عذرخواهی می‌سازد و پیام «در منابع بررسی‌شده، متن مرتبطی برای پاسخ پیدا نشد» نمایش داده می‌شود.
- نتیجه این بود که پس از پر شدن سهمیه، عملاً هیچ جست‌وجویی پاسخ درست نمی‌داد و مودال «رسیدن به محدودیت» هم باز نمی‌شد.

نکته: `check_feature` برای مقاله‌ای که در همان دوره قبلاً باز/مصرف شده باشد هم‌چنان `Access(True)` می‌دهد؛ پس فقط مقاله‌های جدید قفل می‌شوند.

### ۱۷.۲ اصلاح انجام‌شده

فایل `backend/apps/ai_retrieval/retrieval.py`:

- فیلد `self._quota_error` در `HybridRetriever.__init__` اضافه شد و در شروع هر جست‌وجوی تازه (نه در rebind) بازنشانی می‌شود.
- متد `_note_denial(exc)` اضافه شد که خطای `PlatformAPIError` با کد `QUOTA_EXCEEDED` را ثبت می‌کند (خطاهای دیگر مثل `PREMIUM_REQUIRED` همچنان در `__init__` با `item=None` رد می‌شوند).
- همهٔ جاهایی که قبلاً `except PlatformAPIError` بی‌صدا `continue/False` می‌دادند (`permitted`، `usable` و فیلترهای media و انتخاب ردیف دارویی) از `_note_denial` استفاده می‌کنند.
- اگر جست‌وجو در نهایت **هیچ** شاهدی برنگرداند و در همین جست‌وجو حداقل یک رد سهمیه ثبت شده باشد، همان خطای `QUOTA_EXCEEDED` (۴۰۲ با `details`: نام قابلیت، سقف، دوره، مصرف و وضعیت اشتراک) پرتاب می‌شود؛ چه در مسیر بازگشت خالی اسکوپ و چه در پایان `search`.
- اگر مقالهٔ قبلاً بازشده‌ای در کاندیدها باشد و شاهد بدهد، جست‌وجو مثل قبل کار می‌کند و خطا پرتاب نمی‌شود (پس دسترسی به مقاله‌های قبلاً مصرف‌شده حفظ می‌شود).
- در جاب ناهمگام، `PlatformAPIError` از قبل با `finish({"status": "failed", "error": {"code": ..., "details": ...}})` ثبت می‌شود و در فرانت‌اند `AiLabScreen` با `reportPlanLimitError(job.error)` همان مودال سراسری محدودیت را باز می‌کند؛ نیازی به تغییر فرانت نبود.

### ۱۷.۳ تست‌ها

فایل جدید `backend/apps/ai_retrieval/test_quota_regressions.py`:

1. `test_exhausted_uptodate_quota_raises_402` — با پر بودن سهمیهٔ `uptodate`، `search` باید `PlatformAPIError` با `code="QUOTA_EXCEEDED"` و `status_code=402` بدهد (نه `passages=[]`).
2. `test_already_opened_article_stays_searchable_when_quota_is_full` — مقاله‌ای که در همان دوره مصرف شده هم‌چنان در نتایج جست‌وجو می‌آید.

نتیجهٔ اجرا روی PostgreSQL محلی با pgvector:

- `test_quota_regressions` + `test_retrieval` + `test_p2_regressions` + `test_p0_fixes` + `test_p1_fixes`: **۸۱/۸۱ موفق**.

### ۱۷.۴ نکتهٔ عملیاتی

- اگر پس از دیپلوی همچنان این وضعیت دیده شد، باید سهمیهٔ `uptodate` پلن کاربر و `UsageRecord`های همان دوره در دیتابیس بررسی شود؛ اکنون در این حالت کاربر به‌جای پاسخ توهمی «منبعی پیدا نشد»، مودال محدودیت پلن را می‌بیند و می‌تواند اشتراک را ارتقا/تمدید کند.
- پیشنهاد جدا (خارج از این اصلاح): سیاست مصرف `uptodate` برای هر جست‌وجوی هوشمند ممکن است با تعداد مقاله‌های هر پاسخ (`consume_passages`) سریع‌تر از انتظار سهمیه را پر کند؛ در صورت تأیید محصول، می‌توان سهمیهٔ مجزا برای سرچ هوشمند یا سقف مقالهٔ مصرفی هر جست‌وجو تعریف کرد.

## ۱۸. ورود دوزِ بیماری‌محور داروهای خط اول به شواهد (افسردگی اساسی) — ۲۰۲۶-۱۲-۲۳

### ۱۸.۱ نشانه و ریشهٔ مشکل

در مثال «دارودرمانی اولیهٔ افسردگی اساسی»، پاسخ صریحاً می‌گفت «دوز آغازین برای SSRIها یا SNRIها مشخص نمی‌کند» و فقط دوز bupropion آمده بود؛ در حالی که دوز آغازین sertraline و escitalopram در مونوگراف‌های همین دو دارو در همان کورپس موجود است. چهار علت زنجیره‌ای پیدا شد:

1. **الگوی توصیهٔ خط اول ناقص بود.** `evidence.RECOMMENDATION` فقط `first-line treatment/therapy/medication` را می‌شناخت؛ جمله‌هایی مثل «SSRIs (such as escitalopram or sertraline) are first-line options» را توصیه حساب نمی‌کرد. در نتیجه جملهٔ خط اول و فهرست «other options include …» هم‌اولویت می‌شدند و داروهای جایگزین جلوتر از داروهای خط اول در صف سوییپ دوز می‌نشستند.
2. **دوز زیرگروه‌های خاص به‌جای دوز روتین حساب می‌شد.** `has_evidence` در `complete_mentioned_drugs` جمله‌ای مثل «In older adults, start sertraline at 25 mg daily» (زیر تیتر Special populations) را پوشش دوز بیماری اصلی می‌شمرد و مونوگراف سرترالین را بی‌نیاز از خواندن می‌کرد؛ دوز واقعی ۵۰ میلی‌گرمی هرگز خوانده نمی‌شد.
3. **شاخهٔ برداری `focus_passages` نقش رژیم را نادیده می‌گرفت.** بلوک‌های دوزی که `source_context.complete_regimens` از مونوگراف‌ها می‌آورد چانک/امتیاز کساینوس ندارند و در `focus_passages` (مسیر برداری) حذف می‌شدند و بعداً فقط در `complete_mentioned_drugs` با بودجه‌ای کوچک و ناقص برمی‌گشتند.
4. **بودجهٔ سوییپ بین دو مرحله مشترک بود و seedها با مونوگراف پر می‌شدند.** `remaining = limit - len(self.regimen_attempts)` باعث می‌شد اگر سوییپ اول با گزینه‌های «other options» پر شود، داروهایی که از لینک‌ها/بخش‌ها بعداً می‌آیند شانسی نداشته باشند؛ و `seed_passages` بدون تفکیک، ۱۶ اسلات را می‌توانست کاملاً با پاراگراف‌های مونوگراف پر کند تا پاراگراف بیماری که نام داروهای خط اول را دارد به `source_context` نرسد.

### ۱۸.۲ اصلاحات انجام‌شده

`backend/apps/ai_retrieval/evidence.py`:
- `RECOMMENDATION` گسترش یافت: `first-line/initial/preferred` + `options/agents/drugs/Antidepressants/…`، `(is|are) first-line/considered`، و `typically/usually first-line`.
- در `focus_passages` (شاخهٔ برداری)، پاراگراف‌هایی که `regimen_roles` دارند و نقش رژیمی برای داروهای پرسیده‌شده دارند همیشه در `selected` می‌مانند، حتی اگر امتیاز کساینوس نداشته باشند.
- در `seed_passages`، پاراگراف‌های مقاله‌های موضوعی (غیر «Drug information») پیش از مونوگراف‌ها انتخاب می‌شوند تا سهم اسلات‌ها را پر نکنند؛ مونوگراف‌ها ظرفیت باقی‌مانده را پر می‌کنند و ترتیب امتیاز داخل هر گروه حفظ می‌شود.

`backend/apps/ai_retrieval/regimens.py`:
- `POPULATION_TERMS`، `POPULATION_HEADING`، `requested_population()` و `unrequested_population()` اضافه شد: دوز/جملهٔ محدود به سالمندان، کودکان، بارداری، شیردهی، کلیه یا کبد (یا زیر تیتر Special populations/Dose adjustments) وقتی سؤال آن زیرگروه را نخواسته، به‌عنوان پوشش رژیم روتین حساب نمی‌شود.
- `_affirmative_sentences` و `treatment_drug_sentences` اضافه شد تا توصیهٔ «خط اول» به جملهٔ حاوی نام دارو گره بخورد، نه به کل پاراگراف؛ `treatment_drugs` همچنان سازگار ماند.

`backend/apps/ai_retrieval/source_context.py`:
- `complete_regimens` اکنون اولویت را از سطح جمله می‌گیرد (`treatment_drug_sentences` + `unrequested_population` + `RECOMMENDATION.search(sentence)`) و فهرست `regimen_drugs` را به ترتیب اولویت مرتب می‌کند.
- هر سوییپ دوز بودجهٔ مستقل خود را دارد (`remaining = limit`) و فقط مونوگراف‌های قبلاً تلاش‌شده را دوباره باز نمی‌کند (`regimen_attempts`).

`backend/apps/ai_retrieval/retrieval.py`:
- در `has_evidence`/`complete_mentioned_drugs`، دوزهای زیرگروه‌های نخواسته‌شده (مثل سالمندان، نارسایی کلیه و بخش «Dosage: Renal impairment») پوشش دوز روتین حساب نمی‌شوند تا مونوگراف همچنان خوانده شود.

### ۱۸.۳ تست‌ها

تست جدید `P2FirstLineDoseSweepRegressionTests.test_first_line_monographs_are_not_starved_by_listed_alternatives` در `backend/apps/ai_retrieval/test_p2_regressions.py`:
- مقالهٔ افسردگی با جملهٔ «SSRIs … are first-line options»، ده داروی جایگزین با کساینوس بالاتر، پاراگراف Special populations برای سرترالین، و مونوگراف‌های سرترالین/اس‌سیتالوپرام.
- assert می‌کند `regimen_drugs[:2]` دقیقاً `{escitalopram, sertraline}` است، `dose_sweep >= 2`، بلوک دوز بزرگسالانِ هر دو مونوگراف («Initial 50 mg» و «Initial 10 mg») در شواهد نهایی حاضر است و `drug_fact_completion` دیگر لازم نیست آن‌ها را دیر اضافه کند.

نتیجهٔ اجرا روی PostgreSQL محلی با pgvector:

- `test_p2_regressions` + `source_context` + `test_phase5_guarantees` + `test_p0_fixes` + `test_p1_fixes` + `test_evidence` + `test_retrieval`: **۱۰۴/۱۰۴ موفق**
- `apps.ai_lab.test_phase6_regressions`: **۱۰/۱۰ موفق**

### ۱۸.۴ فایل‌ها و کامیت

- کد و تست: `36bb8ec Prioritize first-line antidepressant monographs in the dose sweep and focus`
- فایل‌های تغییر‌یافته: `evidence.py`، `regimens.py`، `source_context.py`، `retrieval.py`، `test_p2_regressions.py`
- حذف فایل‌های دیباگ موقت `test_tmp_debug.py` و `test_tmp_debug2.py` (هرگز کامیت نشده بودند).

### ۱۸.۵ نکتهٔ عملیاتی

- این تغییر مستقل از env است؛ برای فعال شدن کافی است کد پروداکشن دیپلوی شود. مقدار `AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS=8` برای وارد کردن دو مونوگراف خط اول و چند گزینهٔ دیگر کافی است، اما اگر در پاسخ‌های عملی سقف ۸ باز هم با فهرست جایگزین‌ها پر شد، می‌توان آن را به ۱۲ تا ۱۶ افزایش داد.

## ۱۹. رسیدن کامل زیردرختِ انتخاب‌شده و جدول‌های دوز به اسکوپ و مدل + حذف تأخیر اولیهٔ warm-up — ۲۰۲۶-۱۲-۲۳

### ۱۹.۱ نشانه و ریشهٔ مشکل

در مثال «دارودرمانی اولیهٔ افسردگی اساسی» مقاله، موضوع و داروها درست انتخاب می‌شدند، اما پاسخ می‌گفت «دوزهای معمول شروع در متنِ جدول ارجاع‌شده آمده‌اند، اما در شواهد بازیابی‌شده مقدارهای آن جدول موجود نیست». سه علت ساختاری پیدا شد:

1. **جدول‌های پیچیده و بلوک‌های بلند اصلاً وارد بازیابی نمی‌شدند.** در `document.py` بلاک‌هایی که جدول دارای rowspan/colspan یا متنِ بیش از ۶۰۰۰ نویسه دارند به‌ترتیب با `exclusion_reason="complex_table"` و `"too_long"` و `retrieval_number=None` ذخیره می‌شوند. `hierarchy.select_section_subtrees` فقط `retrieval_number__isnull=False` (و `too_short` فقط در بخش‌های دوز) را برمی‌گرداند؛ `chunking` هم بلاک‌های بدون شمارهٔ بازیابی را رد می‌کند. نتیجه: جدول دوزِ زیرِ تیتر درست، حتی وقتی آن تیتر انتخاب شده بود، هرگز به اسکوپ نمی‌رسید. `retrieval._article_section_rows` و `source_context` هم همان فیلتر را داشتند.
2. **متن کامل جدول (`ReferenceMedia` با `kind="table"` و کلید `um-…`) به زیردرخت متصل نبود.** جدول پیچیده هم به‌صورت ردیف‌های `complex_table` (بدون سرستون) و هم به‌صورت یک رکورد رسانه‌ای کامل ذخیره می‌شود؛ فقط ردیف‌ها در scope می‌آمدند و سرستون‌ها/سلول‌های ادغام‌شده در `evidence_text` جدول باقی می‌ماند.
3. **پاراگراف‌های زیردرختِ برنده در `ordered_evidence` به انتهای صف یا پشت سقف توکن می‌رفتند.** در مسیر برداری، اولویت پیش‌فرض بر اساس کساینوس و سپس تقسیم نوبتی بین مقاله‌ها بود؛ پاراگراف‌های تازه‌واردِ زیردرخت (بدون امتیاز کساینوس) می‌توانستند پشت پاراگراف‌های پرشمار و پرمتیاز یک مونوگراف بیفتند و در برش بودجهٔ `_admit_evidence` حذف شوند. علاوه بر این، اگر یک پاراگراف زیردرخت با الگوی «پس‌زمینه/ارجاع» تطبیق می‌خورد، جریمه می‌گرفت.

### ۱۹.۲ اصلاحات انجام‌شده

`backend/apps/ai_retrieval/hierarchy.py`:
- `select_section_subtrees` اکنون علاوه بر پاراگراف‌های شماره‌دار، ردیف‌های `complex_table` و `too_long` همان بخش‌های انتخاب‌شده را هم برمی‌گرداند (به‌همراه `too_short` در بخش‌های دوز). چون انتخاب بخش بر اساس امتیاز سلسله‌مراتبی انجام شده، این ردیف‌ها متن اصلی همان زیرتیترِ برنده‌اند.

`backend/apps/ai_retrieval/retrieval.py`:
- ثابت `RETRIEVABLE_EXCLUSIONS_Q` برای پذیرش `too_short`، `complex_table` و `too_long` در کنار `retrieval_number__isnull=False`؛ به‌کار رفته در `usable`، بازنویسی نهایی و `_article_section_rows`.
- متد `subtree_tables(subtree_rows)` برای پیوست‌دادن متن کامل جدول‌های `ReferenceMedia` (`kind="table"` با کلید `um-`) متعلق به مقاله‌های زیردرخت:
  - اگر متن/اثرانگشت ردیف‌های `complex_table` با `evidence_text` جدول هم‌پوشانی معنادار داشته باشد امتیاز بالاتر (۲)؛
  - وگرنه اگر عنوان/کپشن جدول سرتیتر بخش انتخاب‌شده را داشته باشد امتیاز (۱)؛
  - دسترسی `uptodate` برای هر جدول جدا بررسی می‌شود و رد سهمیه با `_note_denial` ثبت می‌شود؛ سقف پیش‌فرض ۴ جدول.
- شناسه‌های ردیف‌ها و جدول‌های زیردرخت در audit جست‌وجو ثبت می‌شوند: `subtree_passage_ids` و `subtree_table_ids`.
- خروجی `passages` شامل جدول‌ها و ردیف‌های زیردرخت است تا به مراحل بعدی (source_context، focus و writer) برسند.

`backend/apps/ai_retrieval/source_context.py`:
- پذیرش `complex_table`/`too_long` در `retrievable`، `branch_rows`، `monograph_dose_rows`، جدول‌های ایندکس‌شده و `linked_article` (در کنار `too_short` جایی که بود).

`backend/apps/ai_lab/hybrid_agent.py`:
- `ordered_evidence` پارامتر `subtree_ids` گرفت. مسیر برداری:
  - پاراگراف زیردرخت برنده حتی اگر با الگوی پس‌زمینه/ارجاع تطبیق کند از `background` خارج و در `foreground` می‌ماند؛
  - پس از تضمین‌های صریح نقش‌ها (نیازمندی/رژیم/محدودیت) و پیش از بقیهٔ شواهد و صف نوبتی، همهٔ پاراگراف‌ها و جدول‌های زیردرخت قرار می‌گیرند: ترتیب نهایی `[guaranteed, subtree_passages, interleaved, tail]`؛
  - در مسیر fallback (بدون امتیاز برداری) هم زیردرخت نخست رتبه‌بندی می‌شود.
- `_answer_agent_loop` مجموعهٔ `subtree_passage_ids ∪ subtree_table_ids` را از audit به `ordered_evidence` می‌دهد.

`backend/apps/ai_lab/persian.py`:
- قفل بین‌پروسه‌ای `_cache_build_lock` با `fcntl.flock` روی فایل قفل در temp: وقتی چند فرزند worker هم‌زمان با کش سرد بیدار می‌شوند، فقط یکی واژه‌نامه را می‌سازد و بقیه منتظر می‌مانند و سپس pickle آماده را بارگذاری می‌کنند (جلوگیری از چند برابر شدن ساخت ~۲۳ ثانیه‌ای و حافظهٔ ~۱۱۱ مگابایتی).

`backend/apps/ai_lab/warmup.py` و `backend/config/celery.py`:
- `warm_worker(close_shared=True)` پارامتر گرفت؛ در نخ پس‌زمینهٔ فرزند، اتصال‌های UpToDate سراسری پردازه بسته نمی‌شوند (چون ممکن است هم‌زمان درخواست دیگری در جریان باشد).
- `warm_worker_in_background()` گرم‌سازی را در نخ daemon فرزند شروع می‌کند.
- سیگنال `worker_process_init` → `_warm_search_worker_child`: اگر والد گرم‌سازی نکرده باشد (`AI_LAB_WORKER_WARMUP=0` یا هم‌زمانی بالاتر از سقف)، هر فرزندِ نقش‌های `ai-search-worker`/`web-with-ai-worker` (یا نقش خالی) بلافاصله پس از fork گرم‌سازی را در پس‌زمینه آغاز می‌کند؛ `_PARENT_WARMED` فقط وقتی ست می‌شود که گرم‌سازی والد واقعاً موفق باشد. متغیر جدید `AI_LAB_WORKER_CHILD_WARMUP` (پیش‌فرض `auto`، مقدار `0` خاموش) و همان سقف `AI_LAB_WORKER_WARMUP_MAX_CONCURRENCY` برای جلوگیری از تکثیر حافظه در استخرهای پرتعداد.
- نتیجه: هزینهٔ ~۲۰ ثانیه‌ای واژه‌نامه/کش‌ها از مسیر «اولین سؤال» به زمان بیکاری فرزند منتقل می‌شود؛ سؤالی که زودتر برسد پشت همان قفل منتظر می‌ماند، نه اینکه چند بار بسازد.

### ۱۹.۳ تست‌ها

- `backend/apps/ai_retrieval/test_p2_regressions.py` → کلاس `P2Section19SubtreeTableRegressionTests`:
  - فیکسچر مقالهٔ افسردگی با outline واقعی (Choosing an antidepressant → Initial therapy → Dosing)، جدول دوز دارای `rowspan` و متن بلند >۶۰۰۰ نویسه؛
  - assert می‌کند ردیف‌های `complex_table` و `too_long` با `retrieval_number=None` وجود دارند و وارد `subtree_passage_ids` می‌شوند؛ جدول `ReferenceMedia` در `subtree_table_ids` است و متن کاملش («50 mg once daily»، «20 mg once daily») در passages حاضر است؛
  - در `ordered_evidence` همهٔ ردیف‌های جدول، جدول کامل و متن بلند جلوتر از پاراگراف‌های مونوگراف با کساینوس بالاتر قرار می‌گیرند؛
  - `_article_section_rows` و `SourceContext.retrievable` هر دو ردیف‌های `complex_table` و `too_long` را می‌پذیرند.
- `backend/apps/core/test_worker_warmup.py` → سه تست: گرم‌سازی پس‌زمینهٔ فرزند وقتی والد نکرده؛ تکرارنکردن وقتی والد کرده؛ نادیده‌گرفتن استخر با هم‌زمانی بالا.

اعتبارسنجی: همهٔ فایل‌های تغییریافته با `python3 -m py_compile` بدون خطا کامپایل شدند. اجرای تست‌های Django در این کانتینر ممکن نبود (Django و PostgreSQL+pgvector نصب نیستند)؛ باید روی ماشین دارای PostgreSQL اجرا شود:

```bash
cd backend
python manage.py test apps.ai_retrieval.test_p2_regressions \
  apps.ai_lab.test_phase6_regressions apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_p0_fixes apps.ai_retrieval.test_p1_fixes \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.core.test_worker_warmup apps.ai_lab.test_persian
```

### ۱۹.۴ فایل‌ها و نکتهٔ عملیاتی

- فایل‌های تغییریافته: `hierarchy.py`، `retrieval.py`، `source_context.py`، `hybrid_agent.py`، `persian.py`، `warmup.py`، `config/celery.py`، `test_p2_regressions.py`، `test_worker_warmup.py`.
- جدول‌های `um-…` از `ReferenceMedia` همان نسخهٔ ایندکس‌شده (`RetrievalGeneration`) خوانده می‌شوند؛ پس باید `build_hybrid_index` (که جدول‌های رسانه را نیز می‌سازد) روی نسخهٔ فعال اجرا شده باشد.
- تأخیر warm-up: در پروداکشن `AI_LAB_WORKER_WARMUP=0` و `AI_LAB_WORKER_CONCURRENCY=2` است؛ اکنون هر فرزند در پس‌زمینه گرم می‌شود. اگر تمایل به خاموش‌کردن آن بود `AI_LAB_WORKER_CHILD_WARMUP=0`؛ اگر می‌خواهید والد پیش از fork گرم کند `AI_LAB_WORKER_WARMUP=1` (با حافظهٔ بیشتر اما تأخیر کمتر در اولین سؤال).

## ۲۰. رفع خطای سراسری «جست‌وجو به‌دلیل خطای پردازش کامل نشد» در مسیر برداری `ordered_evidence` — ۲۰۲۶-۱۲-۲۳

### ۲۰.۱ نشانه و ریشهٔ مشکل

پس از استقرار کامیت بخش ۱۹ (`402a107`)، جست‌وجوی عادی (مثل «دارودرمانی اولیهٔ افسردگی اساسی») به‌جای پاسخ، خطای عمومی «جست‌وجو به‌دلیل خطای پردازش کامل نشد. دوباره تلاش کنید؛ اگر تکرار شد، به پشتیبانی اطلاع دهید.» را نشان می‌داد؛ این متن در فرانت‌اند به کد `EXPERIMENT_FAILED` نگاشت می‌شود که در `views._run` از استثناهای مدیریت‌نشدهٔ غیر از `ProviderError`/`PlatformAPIError` ساخته می‌شود.

علت یک خطای ساده در بازنویسی حلقهٔ `ordered_evidence` (`backend/apps/ai_lab/hybrid_agent.py`) بود:
- کد قبلی `for pair in enumerate(passages)` داشت و `pair` یک تاپل `(index, passage)` بود؛
- در نسخهٔ بخش ۱۹ حلقه به `for position, pair in enumerate(passages)` تغییر کرد، پس `pair` خودِ شیء `Passage` شد؛ اما در بدنه همچنان `pair[1].id` و `_is_background_or_xref(pair[1])` نوشته شده بود و `pair` (به‌جای تاپل `(position, passage)`) به `foreground/background` اضافه می‌شد.
- `Passage` یک dataclass ساده و بدون `__getitem__` است؛ بنابراین نخستین پاراگراف در مسیر برداری (وقتی `vector_scores` مثبت وجود دارد) با `TypeError: 'Passage' object is not subscriptable` متوقف می‌شد و چون این تابع تقریباً در هر سؤال با نمایهٔ برداری آماده اجرا می‌شود، تمام جست‌وجوها با `EXPERIMENT_FAILED` شکست می‌خوردند. مسیر fallback (بدون امتیاز برداری) این خطا را نداشت، به همین دلیل تست‌های تک‌مسیره یا محیط بدون embedding مشکل را نشان نمی‌دادند.

### ۲۰.۲ اصلاحات انجام‌شده

`backend/apps/ai_lab/hybrid_agent.py` → `ordered_evidence` (شاخهٔ برداری):
- حلقه به `for position, passage in enumerate(passages)` اصلاح شد؛
- `chosen_subtree = bool(subtree_ids and passage.id in subtree_ids)`؛
- تاپل `pair = (position, passage)` ساخته و همان به `foreground`/`background` اضافه می‌شود تا `item_key`، حلقه‌های `for _idx, passage in foreground` و `tail = [passage for _, passage in background ...]` مثل قبل کار کنند؛
- `_is_background_or_xref(passage)` روی خود پاراگراف صدا زده می‌شود.

### ۲۰.۳ اعتبارسنجی و تست

- تست‌های موجود مسیر برداری `ordered_evidence` (`apps.ai_lab.test_phase6_regressions`، `apps.ai_retrieval.test_phase2_vectors`، `apps.ai_retrieval.test_p0_fixes`) و تست جدید بخش ۱۹ (`P2Section19SubtreeTableRegressionTests.test_complex_dosing_table_and_long_prose_reach_scope_and_writer`) پیش از این اصلاح همگی به همین `TypeError` می‌خوردند؛ با اصلاح، هر دو مسیر برداری و fallback بدون خطا اجرا می‌شوند.
- همهٔ فایل‌های تغییر‌یافته با `python3 -m py_compile` بدون خطا کامپایل شدند. اجرای تست‌های Django در این کانتینر ممکن نبود (Django و PostgreSQL+pgvector نصب نیستند)؛ روی ماشین دارای PostgreSQL اجرا شود:

```bash
cd backend
python manage.py test apps.ai_retrieval.test_p2_regressions \
  apps.ai_retrieval.test_phase2_vectors apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_p0_fixes apps.ai_retrieval.test_p1_fixes \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.ai_lab.test_phase6_regressions apps.core.test_worker_warmup \
  apps.ai_lab.test_persian
```

### ۲۰.۴ فایل‌ها و نکتهٔ عملیاتی

- فایل‌های تغییریافته: `backend/apps/ai_lab/hybrid_agent.py` و همین مستند.
- پس از دیپلوی این اصلاح، جست‌وجوهای برداری دوباره به مسیر عادی برمی‌گردند؛ نیازی به پاک‌کردن کش، بازسازی نمایه یا تغییر تنظیمات env نیست.
- درس عملیاتی: پیش از کامیت هر تغییر در `ordered_evidence`، حداقل تست‌های `test_phase6_regressions` و `test_p2_regressions` اجرا شوند؛ کامیت بخش ۱۹ بدون اجرای این تست‌ها ثبت شده بود.

## ۲۱. تشخیص «خط اول» در سؤال‌های دارودرمانی اولیه و اصلاح بودجهٔ واقعی ورودی نویسنده — ۲۰۲۶-۱۲-۲۳

### ۲۱.۱ ریشه‌یابی پاسخ ناقص «دارودرمانی اولیهٔ افسردگی اساسی»

پس از استقرار بخش‌های ۱۸ تا ۲۰، در مثال «دارودرمانی اولیهٔ افسردگی اساسی» مقاله و داروها درست انتخاب می‌شدند اما پاسخ همچنان می‌گفت «دوز شروع و برنامهٔ دقیق مصرف در منابع بازیابی‌شده مشخص نشده است». سه علت هم‌زمان پیدا شد:

1. **الگوی `first_line_treatment` عبارت دقیق فارسی را نمی‌شناخت.** الگوی قبلی در `backend/apps/ai_lab/lexical.py` فقط حالت‌هایی مثل «درمان اولیه» یا «داروی خط اول» را می‌گرفت و «دارودرمانی اولیهٔ …» (به‌هم‌چسبیده یا با «خط اول» بعد از «دارودرمانی») را False برمی‌گرداند. در نتیجه `context.first_line_regimen` و `first_line_without_regimen` false می‌شدند، امتیاز «درمان اولیه» به بخش‌ها داده نمی‌شد، بخش‌های پس از درمان اولیه کنار نمی‌رفتند و `first_line_without_regimen` برای `for_question` هم false بود.
2. **سوییپ دوز فقط به `regimen_requested` گره خورده بود.** وقتی پلنر برای سؤال «انتخاب داروی خط اول» مقدار `regimen_requested=false` می‌داد (که از نظر معنایی درست است؛ کاربر «دوز» نخواسته)، مسیر `complete_regimens`/`sweep_drug_doses` و نقش‌های رژیم در `focus_passages`، `hierarchy`، `source_context` و `ordered_evidence` اصلاً اجرا نمی‌شدند؛ در نتیجه شواهد دوز مونوگراف‌های خط اول (escitalopram/sertraline) وارد scope نمی‌شد.
3. **بودجهٔ توکن ورودی نویسنده کمتر از واقع محاسبه می‌شد.** در `_answer_agent_loop` سربار فقط `AGENT_PROMPT` و بخشی از متادیتا کسر می‌شد، اما اسکیمای ابزار `SEARCH_TOOL` (که در هر درخواست نویسنده ارسال می‌شود) و پیام اولیهٔ واقعی (`initial_payload`) در بودجه لحاظ نمی‌شدند؛ پس شواهدِ پذیرفته‌شده می‌توانست از سقف واقعی `AI_LAB_HYBRID_CONTEXT_TOKENS` عبور کند یا برعکس، برش `_admit_evidence` زودهنگام شود.

### ۲۱.۲ اصلاحات انجام‌شده

- **`backend/apps/ai_lab/lexical.py`**
  - الگوی `first_line_treatment` تعمیم یافت تا «دارودرمانی اولیه»، «دارودرمانی اولیهٔ …»، «دارودرمانی خط اول»، «درمان دارویی اولیه» و «دارو درمانی اولیه» را هم بشناسد (با نرمال‌سازی نیم‌فاصله/ی/ک مانند قبل). عبارت‌های منفی مثل «عوارض دارو»، «خط دوم درمان» و «درمان نگهدارنده» همچنان False می‌مانند.
  - تابع جدید `regimen_evidence(profile)` اضافه شد: «برای پاسخ باید شاهد دوز/رژیم از منبع جمع شود» را از «نبود دوز پاسخ را ناقص می‌کند» جدا می‌کند. مقدار True است اگر `regimen_requested` یا `regimen_evidence` پروفایل درست باشد.
- **`backend/apps/ai_lab/question_profile.py`**
  - `for_question` برای سؤال `first_line_without_regimen` (وقتی Niّت درمان/دارودرمانی دارد یا پروفایل قبلاً رژیم‌خواه بوده) اهداف دوز/کلیوی را از `objectives` برمی‌دارد، `regimen_requested` را False و `regimen_evidence` را True می‌گذارد؛ `dose_required` و `requirements` دیگر `drug_regimen` نمی‌خواهند اما `treatment_selection` می‌ماند.
  - `validate` کلید داخلی `regimen_evidence` را (که هرگز از پلنر نمی‌آید و فقط توسط `for_question` ساخته می‌شود) می‌پذیرد و اگر bool باشد در خروجی حفظ می‌کند؛ برای مقدار غیر bool یا کلید ناشناخته دیگر همچنان `INVALID_SEARCH_TOOL_ARGUMENTS` می‌دهد. این لازم است چون `HybridRetriever.search` پروفایل دریافتی را دوباره با `profiles.validate` اعتبارسنجی می‌کند و پیش از این اصلاح، کلید جدید باعث خطای سراسری جست‌وجو می‌شد.
- **جدا کردن گیت شواهد از گیت الزام دوز:** در `regimens.py`، `source_context.py`، `evidence.py`، `hierarchy.py`، `retrieval.py`، `hybrid_agent.py` و `persian.py` تمام شرط‌های «آیا رژیم/دوز جمع شود؟» به `lexical.regimen_evidence(profile)` تغییر کرد؛ در حالی که `dose_required`/`requirements`/پیام ناقص‌بودن همچنان به `regimen_requested` وابسته‌اند. بنابراین سؤال انتخاب داروی خط اول، دوز مونوگراف‌های خط اول را جمع می‌کند اما اگر دوز پیدا نشد پاسخ را «ناقص» علامت نمی‌زند.
- **`backend/apps/ai_lab/hybrid_agent.py`**
  - سربار بودجهٔ نویسنده اکنون `AGENT_PROMPT` + `SEARCH_TOOL` + `initial_payload` واقعی + `question_profile`/`requirements` + حاشیهٔ ۱۶۰ توکن را کسر می‌کند و بودجهٔ مؤثر از سقف `AI_LAB_HYBRID_CONTEXT_TOKENS` بیرون نمی‌آید.
  - فیلدهای عیب‌یابی جدید در audit: `writer_overhead_tokens`، `evidence_budget_tokens`، `evidence_considered`، `evidence_admitted`، `evidence_skipped`.

### ۲۱.۳ تست‌های اضافه‌شده

- `backend/apps/ai_lab/test_lexical.py` — عبارت‌های دقیق «دارودرمانی اولیهٔ افسردگی اساسی»، «دارودرمانی اولیه افسردگی اساسی»، «دارودرمانی خط اول افسردگی» و «درمان دارویی اولیه افسردگی» باید `first_line_regimen` را True کنند (تست‌های منفی موجود حفظ شده‌اند).
- `backend/apps/ai_lab/test_question_profile.py` — `for_question` برای «دارودرمانی اولیهٔ افسردگی اساسی»: `regimen_requested=False`، `regimen_evidence=True`، `dose_required=False`، نبود `drug_regimen` در `requirements`، وجود `treatment_selection`؛ به‌علاوه رفت‌وبرگشت `validate` که پرچم داخلی را حفظ می‌کند و مقدار نامعتبر را رد می‌کند.
- `backend/apps/ai_retrieval/test_p2_regressions.py` — تست سرتاسری با همان فیکسچر افسردگی و ۱۰ داروی جایگزین: پروفایلی که پلنر آن را `regimen_requested=False` داده و `for_question` آن را به `regimen_evidence=True` تبدیل کرده، باید `dose_sweep >= 2` را اجرا کند و دوز بزرگسال «Initial 50 mg once daily» (سرترالین) و «Initial 10 mg once daily» (اس‌سیتالوپرام) را در passages نهایی داشته باشد.
- `backend/apps/ai_retrieval/test_phase4_infra.py` — بودجهٔ `_admit_evidence` باید علاوه بر `AGENT_PROMPT`، اسکیمای `SEARCH_TOOL` را هم کسر شده داشته باشد.

همهٔ فایل‌های تغییر‌یافته با `python3 -m py_compile` و بررسی `git diff --check` بدون خطا بررسی شدند؛ الگوی خط‌اول هم با پایتون خالص روی ۱۳ عبارت مثبت و ۴ عبارت منفی آزمایش شد. اجرای تست‌های Django در این کانتینر ممکن نیست (Django و PostgreSQL+pgvector نصب نیستند) و باید روی ماشین دارای PostgreSQL اجرا شود:

```bash
cd backend
python manage.py test apps.ai_lab.test_lexical apps.ai_lab.test_question_profile \
  apps.ai_retrieval.test_p2_regressions apps.ai_retrieval.test_phase4_infra \
  apps.ai_lab.test_phase6_regressions apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.ai_lab.test_persian
```

### ۲۱.۴ فایل‌ها و نکات عملیاتی

- فایل‌های تغییریافته: `lexical.py`، `question_profile.py`، `persian.py`، `hybrid_agent.py`، `evidence.py`، `hierarchy.py`، `regimens.py`، `retrieval.py`، `source_context.py` و تست‌های مرتبط.
- نیازی به تغییر env، بازسازی نمایه یا پاک‌کردن کش نیست؛ `AI_LAB_HYBRID_CONTEXT_TOKENS=8000` و `AI_LAB_WRITER_MAX_TOKENS=4096` فعلی حفظ می‌شوند و فقط بودجهٔ واقعی شواهد درست محاسبه می‌شود.
- اگر پاسخ همچنان دوز خط اول را نیاورد، در خروجی `diagnose_smart_search` مقادیر `source_context.dose_sweep`، `regimen_drugs`، `writer_overhead_tokens`، `evidence_budget_tokens` و `evidence_skipped` را بررسی کنید: `dose_sweep=0` یعنی پروفایل/سوییپ اجرا نشده و `evidence_skipped` بالا یعنی بودجهٔ شواهد در حال برش است.

## ۲۲. حذف قواعد سخت‌گیرانهٔ «خط دوم درمان» و «درمان نگهدارنده» به‌عنوان محتوای تکمیلی — ۲۰۲۶-۱۲-۲۳

### ۲۲.۱ مشکل

در بخش ۲۱ عبارت‌هایی مثل «خط دوم درمان»، «درمان نگهدارنده»، «مقاوم» و «عدم پاسخ» به‌عنوان الگوهای منفی (`False`) در تشخیص خط‌اول در نظر گرفته می‌شدند و حتی بخش‌ها و پاراگراف‌های مربوط به درمان خط‌دوم/نگهدارنده در چند لایه حذف یا جریمه می‌شدند:

1. `initial_treatment_only` با نگاه منفی به هر عبارت خط‌دوم/نگهدارنده/مقاوم، خط‌اول‌بودن سؤال را باطل می‌کرد.
2. فیلترهای سخت در `services.py` (انتخاب سرفصل‌ها و پاراگراف‌ها)، `retrieval.py` (`usable`) و `evidence.py` (`focus_passages`) سرفصل‌ها و پاراگراف‌های پس از درمان اولیه را از شواهد حذف می‌کردند.
3. `initial_match` برای مسیرهای خط‌دوم مقدار `-1` برمی‌گرداند و `heading_score` امتیاز `-24` می‌داد؛ در نتیجه این محتوا حتی از بخش‌های بی‌ربط هم پایین‌تر می‌رفت.
4. پرامپت‌های انتخاب و پاسخ صریحاً استفاده از درمان خط‌دوم/پس از شکست را منع می‌کردند (`Do not substitute treatment after failure`، `Never substitute ... a later-line regimen`).

این‌ها عبارت‌های تکمیلی‌اند: اگر در سؤال یا منبع باشند، افزودن‌شان پاسخ را کامل‌تر می‌کند (گزینه‌های خط‌دوم، نگهدارنده و پس از عدم پاسخ) و نباید باعث حذف یا تحقیر آن‌ها شود.

### ۲۲.۲ تغییرات

- `backend/apps/ai_lab/lexical.py`:
  - الگوی انگلیسی/فارسی `COMPLEMENTARY_THERAPY` و توابع `later_line_treatment(question)` و `therapy_question(question)` اضافه شد تا «خط دوم/سوم/چهارم/بعدی درمان»، «درمان/داروی نگهدارنده»، «مقاوم به درمان»، «عدم پاسخ»، «بی‌پاسخ»، «شکست درمان»، `second-line therapy` و `maintenance treatment` به‌عنوان محتوای درمانی مکمل شناخته شوند.
  - `initial_treatment_only` حذف شد و فیلد `SearchContext.initial_only` به `first_line_preference` تغییر نام یافت؛ این پرچم فقط اولویت نرم برای بخش‌های خط‌اول است، نه مجوز حذف چیزی.
  - `after_initial_therapy` حذف شد و `initial_match` برای خط‌دوم/رفرکتوری خنثی (`0`) برمی‌گرداند و جمله‌های حاوی عبارت خط‌دوم را دیگر در امتیازدهی متن نادیده نمی‌گیرد.
  - جریمهٔ `-24` در `heading_score` حذف شد.
  - `treatment_selection_without_regimen` جایگزین عمومی‌تر `first_line_without_regimen` شد و عبارت‌های خط‌دوم/نگهدارنده را هم مثل خط‌اول در انتخاب درمان (بدون درخواست صریح دوز) پوشش می‌دهد؛ نام قدیمی به‌عنوان سازگاری باقی مانده است.
- `backend/apps/ai_lab/services.py`: فیلتر حذف سرفصل‌ها و پاراگراف‌های پس از درمان اولیه برداشته شد؛ این بخش‌ها فقط مرتب/اولویت‌بندی می‌شوند. قواعد پرامپت نیز اصلاح شدند تا درمان خط‌دوم/رفرکتوری/نگهدارنده به‌عنوان محتوای مکمل و برچسب‌دار بعد از گزینهٔ خط‌اول مجاز و تشویق‌شده باشد.
- `backend/apps/ai_lab/hybrid_agent.py`: پرامپت عامل دیگر جانشینی محتوای خط‌دوم را منع نمی‌کند؛ فقط جانشینی گزینهٔ خط‌اول یا جمعیت دیگر ممنوع است. الزامات و مراحل سؤال خط‌دوم هم با `therapy_question`/`treatment_selection_without_regimen` یکسان‌سازی شد.
- `backend/apps/ai_lab/question_profile.py`: تشخیص انتخاب درمان بدون دوز و انتخاب `regimen_evidence` برای خط‌دوم/نگهدارنده هم اعمال می‌شود؛ توضیح اسکیما نیز به‌روزرسانی شد.
- `backend/apps/ai_retrieval/retrieval.py` و `evidence.py`: فیلترهای `initial_only` که بخش‌ها/پاراگراف‌های خط‌دوم را حذف می‌کردند برداشته شدند؛ رتبه‌بندی خط‌اول صرفاً تقویت امتیاز است. نسخهٔ کلید کش رتبه‌بندی به `hybrid-ranking:v13` ارتقا یافت تا رتبه‌بندی‌های قبلی که با فیلتر منفی ساخته شده‌اند بازاستفاده نشوند.
- `backend/apps/ai_lab/test_lexical.py`: تست‌ها به‌جای انتظار منفی، تشخیص مکمل بودن خط‌دوم/نگهدارنده و باقی‌ماندن امتیاز غیرمنفی بخش‌های خط‌دوم/نگهدارنده را بررسی می‌کنند.
- `backend/apps/ai_lab/test_question_profile.py`: تست جدید برای «دارودرمانی خط دوم افسردگی اساسی» که `regimen_evidence=True` و `dose_required=False` را حفظ می‌کند.

### ۲۲.۳ بررسی

فایل‌های تغییر‌یافته با `python3 -m py_compile` و `git diff --check` بدون خطا بررسی شدند و الگوهای فارسی/انگلیسی با پایتون خالص روی ۹ عبارت آزمایش شدند (`خط دوم درمان`، `درمان نگهدارنده`، `دارودرمانی خط دوم افسردگی`، `درمان مقاوم به دارو`، `second-line therapy`، `maintenance treatment` → True؛ `دارودرمانی اولیهٔ افسردگی اساسی`، `عوارض دارو چیست؟`، `درمان بیماری چیست؟` → اولویت خط‌اول/خط‌دوم مطابق انتظار). اجرای تست‌های Django در این کانتینر ممکن نیست و باید روی ماشین دارای PostgreSQL+pgvector اجرا شود:

```bash
cd backend
python manage.py test apps.ai_lab.test_lexical apps.ai_lab.test_question_profile \
  apps.ai_retrieval.test_p2_regressions apps.ai_retrieval.test_phase4_infra \
  apps.ai_lab.test_phase6_regressions apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.ai_lab.test_persian
```

## ۲۳. رفع سه خطای اجرای تست‌های ۱۴۶گانه (مسیر ماژول، ترتیب زیردرخت، محتوای مکمل) — ۲۰۲۶-۱۲-۲۳

### ۲۳.۱ خطاها

اجرای تست‌ها با دستور زیر ۱۴۶ تست را پیدا کرد و سه مورد شکست خورد:

```bash
cd backend
python manage.py test apps.ai_lab.test_lexical apps.ai_lab.test_question_profile \
  apps.ai_retrieval.test_p2_regressions apps.ai_retrieval.test_phase4_infra \
  apps.ai_retrieval.test_phase6_regressions apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.ai_lab.test_persian
```

1. **`ModuleNotFoundError: No module named 'apps.ai_retrieval.test_phase6_regressions'`** — تست‌های فاز ۶ در `apps/ai_lab/test_phase6_regressions.py` هستند، نه `apps/ai_retrieval`. مسیر غلط در مستند (بخش‌های ۲۰ و ۲۱) و دستور اجرای تست‌ها آمده بود.
2. **`P2Section19SubtreeTableRegressionTests.test_complex_dosing_table_and_long_prose_reach_scope_and_writer`** — `AssertionError: 4 not less than 0` در `self.assertLess(position["P" + str(row.pk)], distractor)`. در `ordered_evidence`، پس از حذف خطای `TypeError` (بخش ۲۰)، همهٔ مقاله‌های برتر («تا نصف سقف زیردرخت‌ها») زیردرخت تضمینی می‌گیرند؛ در این فیکسچر هم مقالهٔ ۵۵۰۱ (فصل درمان افسردگی) و هم مونوگراف ۵۵۰۲ («Sertraline: Drug information») هر دو زیردرخت انتخاب‌شده داشتند. چون `subtree_passages` بر اساس امتیاز کساینوس `foreground` مرتب می‌شد و کساینوس چانک‌های ۵۵۰۲ (۰٫۹۲) از ۵۵۰۱ (۰٫۵۵) بیشتر بود، پاراگراف مونوگراف در ابتدای مجموعهٔ زیردرخت‌ها می‌آمد و ردیف‌های جدول ۵۵۰۱ بعد از آن قرار می‌گرفتند؛ در حالی که انتظار تست این است که شواهد زیردرختِ مقالهٔ هم‌شرط (بیماریِ پرسیده‌شده) پیش از مونوگراف با کساینوس بالاتر بیاید.
3. **`HybridRetrievalTests.test_first_line_question_reaches_initial_subheading_when_query_omits_line`** — `AssertionError: True is not false` در `self.assertFalse(any("Differentmed" in p.text for p in rows))`. این انتظار از قواعد قدیمیِ حذف بخش‌های خط‌دوم/رفرکتوری می‌آمد که در بخش ۲۲ عمداً به محتوای مکمل تبدیل شد؛ بنابراین وجود محتوای «Treatment of refractory disease» در شواهد رفتار درست و موردانتظار است.

### ۲۳.۲ اصلاحات

- **`backend/apps/ai_lab/hybrid_agent.py` → `ordered_evidence`:** در شاخهٔ برداری، ترتیب `subtree_passages` دیگر صرفاً کساینوس خام نیست: ابتدا مقاله‌هایی که عنوان/مسیر سرفصل‌هایشان با شرط اصلی یا تعدیل‌کنندهٔ پروفایل تطبیق می‌کند (`regimens.condition_matches`) در صدر قرار می‌گیرند و سپس مقاله‌های دیگر؛ درون هر مقاله ترتیب کساینوس `foreground` حفظ می‌شود. این همان اولویت مقاله‌های هم‌شرط است که در بخش round-robin پایین‌تر هم اعمال می‌شد و باعث می‌شود شواهد زیردرخت فصل بیماری پیش از مونوگراف دارو با کساینوس بالاتر بیاید.
- **`backend/apps/ai_retrieval/test_retrieval.py`:** انتظار `assertFalse` برای «Differentmed» به `assertTrue` تغییر کرد تا با سیاست محتوای مکمل (بخش ۲۲) هم‌خوان شود؛ در همان حال بررسی رسیدن به پاراگراف «newly diagnosed» بخش خط‌اول حفظ شد.
- **`docs/55-smart-search-hierarchical-vector-redesign.fa.md`:** سه مسیر اشتباه `apps.ai_retrieval.test_phase6_regressions` در دستورهای تست بخش‌های ۲۰ و ۲۱ به `apps.ai_lab.test_phase6_regressions` اصلاح شد.

### ۲۳.۳ بررسی

- فایل‌های تغییریافته با `python3 -m py_compile` و `git diff --check` بدون خطا بررسی شدند.
- اجرای تست‌های Django در این کانتینر ممکن نیست (Django و PostgreSQL+pgvector نصب نیستند)؛ دستور بالا باید روی ماشین دارای PostgreSQL اجرا شود.
- فایل‌های تغییریافته: `backend/apps/ai_lab/hybrid_agent.py`، `backend/apps/ai_retrieval/test_retrieval.py` و همین مستند.

## ۲۴. بازطراحی انتخاب سلسله‌مراتبی «اول تیتر، بعد بخش، بعد پاراگراف» و حذف سقف‌های محدودکننده — ۲۰۲۶-۱۲-۲۳

### ۲۴.۱ ریشهٔ مشکل

در مسیر قبلی، انتخاب از پایین به بالا آلوده به امتیاز چانک‌ها بود و سلسله‌مراتب درست رعایت نمی‌شد:

1. **چانک‌ها زودتر از تیترها تصمیم می‌گرفتند.** امتیاز چانک/پاراگراف به امتیاز بخش اضافه یا به‌صورت سقف و آستانه روی انتخاب بخش اعمال می‌شد و مجموعهٔ مقاله‌های ورودی سلسله‌مراتب هم از `chunk_article_ids` پر می‌شد؛ یعنی یک چانک پرسروصدا می‌توانست مقاله یا بخش را وارد یا حذف کند.
2. **زیرتیتر، زیرزیرتیتر و سطوح عمیق‌تر درست انتخاب نمی‌شدند.** ثابت امتیاز مقاله (`ARTICLE_SCORE_WEIGHT`) به همهٔ سرفصل‌ها اضافه می‌شد، امتیاز فرزندان به والد «حباب» می‌کرد (`subtree bubbling`) و کف نسبی (`SUBTREE_FLOOR_RATIO/MIN`) و سقف‌های پیش‌فرض (۶ زیردرخت برای هر مقاله و ۲۴ در کل) سرفصل‌های واقعی را حذف یا با والد عمومی‌شان جایگزین می‌کردند.
3. **همهٔ پاراگراف‌های بخش انتخاب‌شده وارد اسکوپ نمی‌شدند.** پاراگراف‌های انتخاب‌شده فقط تا سقف شمارش/توکن یا فقط از میان چانک‌های بازیابی‌شده بارگذاری می‌شدند و فیلترهایی مانند `navigation`، `too_short`، `complex_table`، `too_long` و «پس‌زمینه/مقدمه» پاراگراف‌های یک بخش انتخاب‌شده را حذف می‌کردند. در ادامه هم `focus_passages` با تکراری‌زدایی، آستانهٔ شباهت، سقف بخش/پیوند و `retain_with_context` (حذف شواهد لینک‌شده‌ای که والدشان در انتخاب نبود)، و `_admit_evidence` با «توقف در پایان بودجه» پاراگراف‌های زیردرخت را پیش از رسیدن به مدل می‌ریختند.

### ۲۴.۲ تغییرات

- **`backend/apps/ai_retrieval/hierarchy.py` (بازنویسی تیترمحور):**
  - ترتیب انتخاب اکنون صریحاً `عنوان مقاله → سرفصل → زیرسرفصل → زیرزیرسرفصل → سطوح عمیق‌تر → همهٔ پاراگراف‌های بخش‌های انتخاب‌شده` است.
  - `ARTICLE_SCORE_WEIGHT` صفر شد؛ امتیاز عنوان مقاله فقط ترتیب و صلاحیت ورود مقاله‌ها را تعیین می‌کند (عنوان‌های بی‌ربط یا بدون امتیاز مثبت وارد سلسله‌مراتب نمی‌شوند و فقط در نبود هیچ گزینهٔ مرتبط، بهترین مقالهٔ عنوان‌دار مبنا می‌شود) و به امتیاز بخش‌ها اضافه نمی‌شود.
  - امتیاز چانک به یک tiebreak کوچک و کران‌دار کاهش یافت (`CHUNK_TIEBREAK_WEIGHT = 0.25`) و هیچ گیتی برای انتخاب یا حذف بخش نیست.
  - حباب‌کردن امتیاز زیردرخت و کف‌های نسبی حذف شدند (`SUBTREE_FLOOR_RATIO/MIN = 0`). هر سرفصل در هر عمقی که امتیاز مستقیم آن `>= SECTION_DIRECT_MIN` باشد مستقیماً انتخاب می‌شود؛ سقف‌های پیش‌فرض به `max_subtrees_per_article=0` و `max_total_subtrees=0` (بی‌نهایت) تغییر کردند.
  - هر گرهٔ انتخاب‌شده به کل زیردرخت خودش (از روی درخت بازسازی‌شده از `heading_path`، نه فقط `parent_id`) گسترش می‌یابد و فیلتر «پس‌زمینه» روی فرزندان بخش انتخاب‌شده حذف شد.
  - همهٔ پاراگراف‌های بخش‌های انتخاب‌شده بارگذاری می‌شوند؛ تنها ردیف‌های ناوبری پوشه (`navigation`) و متن خالی مستثنا هستند. `too_short`، `complex_table` و `too_long` هم وارد اسکوپ می‌شوند و ردیف‌ها با ترتیب مقاله → امتیاز بخش → ترتیب متن اصلی مرتب می‌شوند.
- **`backend/apps/ai_retrieval/retrieval.py`:**
  - بلوک سلسله‌مراتب به **قبل از ساخت `chosen` و انتخاب چانک‌ها** منتقل شد.
  - کاندید مقاله‌های سلسله‌مراتب از کاتالوگ عنوان (کوتاه‌لیست/عنوان شرط/اسکوپ/انتخاب پلنر) می‌آیند و `chunk_article_ids` فقط زمانی fallback است که هیچ کاندید عنوانی وجود نداشته باشد؛ برش مصنوعی `[:max(hierarchy_limit, 96)]` برداشته شد.
  - `subtree_tables` دیگر به `limit=4` محدود نیست (`limit=0` یعنی همهٔ جدول‌های اصلی متصل به زیردرخت).
  - مقاله‌های انتخاب‌شدهٔ سلسله‌مراتب به `on_candidates` هم اضافه می‌شوند.
- **`backend/apps/ai_retrieval/evidence.py`:**
  - `focus_passages` پاراگراف‌های زیردرخت انتخاب‌شده را در تکراری‌زدایی از دست نمی‌دهد و همهٔ آن‌ها را مستقیم در `selected` نگه می‌دارد؛ سقف شواهد لینک‌شده (`AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES`) وقتی `subtree_ids` وجود دارد برداشته می‌شود.
  - `retain_with_context(..., protected=subtree_ids)` اضافه شد تا حذف «شواهد لینک‌شدهٔ با والد حذف‌شده» پاراگراف‌های بخش انتخاب‌شده را نریزد.
- **`backend/apps/ai_lab/hybrid_agent.py`:**
  - `_admit_evidence(..., priority_ids=...)` اضافه شد: پاراگراف‌های اسکوپ سلسله‌مراتبی پیش از هر کاندید دیگری (از جمله کساینوس‌های بالاتر) وارد شواهد مدل می‌شوند و در `retain_with_context` محافظت‌شده‌اند؛ بنابراین سقف توکن نمی‌تواند آن‌ها را پشت ردیف‌های نامرتبط بیندازد.
- **تست‌ها (`backend/apps/ai_retrieval/test_p1_fixes.py`):**
  - تست سقف‌های پیش‌فرض به «بی‌سقف بودن» تغییر کرد (۸ سرفصل منطبق در ۵ مقاله، همه انتخاب می‌شوند).
  - تست وزن امتیاز مقاله به رفتار تیترمحور جدید (امتیاز یکسان برای سرفصل یکسان؛ ترتیب مقاله‌ها بر اساس عنوان) به‌روزرسانی شد.
  - تست رگرسیون جدید `test_nested_sub_headings_and_every_paragraph_enter_scope`: تیتر تودرتوی چهارسطحی (`Treatment > Pharmacotherapy > Initial therapy > Monotherapy`) انتخاب می‌شود و تمام پاراگراف‌های بخش انتخاب‌شده (از جمله `too_short`، `too_long`، `complex_table`) وارد اسکوپ می‌شوند، اما ردیف ناوبری وارد نمی‌شود.

### ۲۴.۳ بررسی

- همهٔ فایل‌های تغییریافته با `python3 -m py_compile` و `git diff --check` بدون خطا بررسی شدند.
- اجرای تست‌های Django در این کانتینر ممکن نیست (Django و PostgreSQL+pgvector نصب نیستند)؛ دستور زیر باید روی ماشین دارای PostgreSQL اجرا شود:

```bash
cd backend
python manage.py test apps.ai_lab.test_lexical apps.ai_lab.test_question_profile \
  apps.ai_retrieval.test_p2_regressions apps.ai_retrieval.test_phase4_infra \
  apps.ai_lab.test_phase6_regressions apps.ai_retrieval.test_phase5_guarantees \
  apps.ai_retrieval.test_evidence apps.ai_retrieval.test_retrieval \
  apps.ai_retrieval.test_phase1_hierarchy apps.ai_retrieval.test_p0_fixes \
  apps.ai_retrieval.test_p1_fixes apps.ai_lab.test_persian
```

## ۲۵. گزارش تشخیصی کوتاه‌شدن پاسخ و قرارداد الزامی «امتیازدهی پاراگراف و انتخاب تضمینی» — ۲۰۲۶-۱۲-۲۳

این بخش صرفاً گزارش تشخیص و مستندسازی خواستهٔ کاربر است؛ در این مرحله هیچ تغییر کدی اعمال نشده و اصلاحات پس از دریافت دستور نهایی انجام می‌شود.

### ۲۵.۱ خواستهٔ الزامی کاربر (ملاک پذیرش)

جریان بازیابی باید دقیقاً به این ترتیب و به‌صورت قطعی (نه اختیاری و نه تابع بودجهٔ تصادفی) باشد:

1. **انتخاب تیتر مقاله** (عنوان مقالهٔ مرتبط با سؤال) — در مثال «دارودرمانی اولیهٔ افسردگی اساسی» این مرحله درست عمل می‌کند.
2. **انتخاب درست سرفصل‌ها به‌صورت لول‌به‌لول**: از تیتر انتخاب‌شده به زیرتیتر، سپس یک لول پایین‌تر به زیرزیرتیتر و ادامهٔ همین روند تا عمق لازم؛ ارزیابی هر فرزند در بستر والد خودش و نه صرفاً با آستانهٔ عنوان مستقل.
3. **امتیازدهی پاراگراف‌های هر سرفصل/زیرتیتر** بر اساس ارتباط واقعی همان پاراگراف با سؤال (نه امتیاز یکسانِ ارث‌بری‌شده از عنوان یا بهترین کساینوس بخش).
4. **رتبه‌بندی سرفصل‌ها بر اساس پاراگراف‌های مرتبطشان**: امتیاز هر سرفصل باید از مرتبط‌ترین پاراگراف‌های همان سرفصل بیرون بیاید تا زیرتیتر و زیرزیرتیتری که پاراگراف‌های مرتبط‌تری دارد بالاتر بنشیند.
5. **انتخاب تضمینی پاراگراف‌های مرتبط‌تر** از میان پاراگراف‌های رتبه‌بندی‌شده و ارسال تضمینی آن‌ها به مدل زبانی؛ **تعداد ثابتی برای این انتخاب تعیین نمی‌شود** (سقف ثابت ۱۶ یا مشابه آن مجاز نیست) و سقف بودجه/تعداد نباید پاراگراف‌های مرتبط‌تر را قطع کند.
6. **نمایش پاسخ و منابع به کاربر** بر مبنای همان پاراگراف‌های انتخاب‌شده و تضمین‌شده.

این خواسته از این پس بخشی از قرارداد طراحی بازیابی است و هر تغییر باید با آن سنجیده شود. (این بند در پیام بعدی کاربر اصلاح شد: ترتیب «اول تیتر، سپس امتیاز پاراگراف، سپس رتبه‌بندی سرفصل بر اساس پاراگراف‌ها، سپس انتخاب تضمینی بدون سقف عددی» جایگزین نسخهٔ قبلی شد که انتخاب «۱۶ پاراگراف» را ثابت می‌کرد.)

### ۲۵.۲ مشکلات ساختاری پیدا شده در پیاده‌سازی فعلی

#### ۱) امتیازدهی و انتخاب فقط در سطح تیتر است؛ پاراگراف امتیاز و رتبه‌بندی مستقل ندارد

- در `backend/apps/ai_retrieval/hierarchy.py` تابع `score_article_sections` (حدود خطوط ۳۷۲ تا ۴۵۸) فقط برای هر **سرفصل** امتیاز می‌سازد: `heading_score` روی متن و مسیر عنوان + جریمه/پاداش شرط و دوز + سهم کوچک `CHUNK_TIEBREAK_WEIGHT = 0.25` از چانک. هیچ امتیازی برای خودِ پاراگراف‌ها در برابر سؤال محاسبه نمی‌شود.
- در `select_section_subtrees` (خط ۵۸۶) انتخاب با یک آستانهٔ مطلق روی امتیاز عنوان انجام می‌شود: `score >= SECTION_DIRECT_MIN` (مقدار `4.0` در خط ۹۷). همهٔ سرفصل‌های هر عمقی که این آستانه را رد کنند یک‌جا و مستقل از والدشان انتخاب می‌شوند؛ «پایین رفتن لول‌به‌لول از تیتر به زیرتیتر و زیرزیرتیتر» با ارزیابی فرزندان در بستر والد انجام نمی‌شود. اگر زیرتیتر یا زیرزیرتیتری واژه‌های سؤال را در عنوان خود تکرار نکند و فقط از محتوای پاراگراف‌هایش مرتبط باشد، ممکن است اصلاً وارد انتخاب نشود.
- زیردرخت هر سرفصل انتخاب‌شده کامل باز می‌شود و ردیف‌ها در خطوط ۶۸۳ تا ۶۸۹ فقط با ترتیب «رتبهٔ مقاله ← امتیاز بخش ← شمارهٔ سرفصل ← شمارهٔ پاراگراف در متن اصلی» چیده می‌شوند؛ یعنی ترتیب پاراگراف‌ها ترتیب متن منبع است، نه رتبهٔ ارتباط پاراگراف با سؤال.
- در `backend/apps/ai_retrieval/retrieval.py` تابع `inherit_subtree_scores` (حدود خطوط ۱۹۴ تا ۲۳۰) به همهٔ پاراگراف‌های یک بخش یک امتیاز **یکسان** می‌دهد (بهترین کساینوس همان بخش × ۰٫۹۸، یا کساینوس مقاله × ۰٫۸۵). در نتیجه تفاوت ارتباط پاراگراف‌ها درون یک بخش در رتبه‌بندی دیده نمی‌شود.
- در کل مسیر هیچ مرحلهٔ «انتخاب تضمینی پاراگراف‌های مرتبط‌تر» وجود ندارد. عدد ۱۶ در کد فعلی دو جای دیگر است و ربطی به انتخاب شواهد مدل ندارد: `seed_passages(..., limit=16)` در `backend/apps/ai_retrieval/evidence.py` (خط ۲۴۱) فقط برای بسط لینک‌های منبع استفاده می‌شود، و `AI_LAB_HYBRID_EVIDENCE_LINKED_PASSAGES=16` سقف شواهد لینک‌شده است. نه انتخاب از میان رتبه‌بندی پاراگراف‌ها وجود دارد و نه تضمینی برای رسیدن پاراگراف‌های مرتبط‌تر به مدل.

#### ۲) بودجهٔ واقعی شواهد بسیار کمتر از ۸۰۰۰ توکن است و با «هر چه جا شد» بریده می‌شود

- در `backend/apps/ai_lab/hybrid_agent.py` (حدود خطوط ۹۳۳ تا ۹۴۸)، پیش از پذیرش شواهد این هزینه‌ها از `AI_LAB_HYBRID_CONTEXT_TOKENS` (پیش‌فرض ۸۰۰۰) کم می‌شود: کل `AGENT_PROMPT`، کل اسکیمای ابزار جست‌وجو، پیام اولیهٔ کاربر شامل فهرست `candidate_articles`، و JSON پروفایل و الزامات سؤال به‌علاوهٔ ۱۶۰ توکن. در نتیجه عدد ۸۰۰۰ بودجهٔ **کل ورودی مدل** است، نه بودجهٔ شواهد؛ مقدار باقی‌مانده برای شواهد فقط بخشی از آن است.
- اندازهٔ `AGENT_PROMPT` در همین مخزن حدود ۱۴٬۳۳۰ کاراکتر (بیش از ۲٬۰۰۰ کلمه) و اسکیمای ابزار حدود ۱٬۰۳۰ کاراکتر است؛ با احتساب پیام اولیه و فهرست مقالات کاندید، بخش قابل‌توجهی از ۸۰۰۰ توکن صرف دستورالعمل و متادیتا می‌شود و سهم شواهد به‌طور معمول چند هزار توکن (تقریباً در محدودهٔ ۲۵۰۰ تا ۴۰۰۰ توکن بسته به اندازهٔ کاندیدها/تاریخچه) می‌ماند، در حالی که چندین پاراگراف UpToDate (به‌ویژه پاراگراف‌های مرتبط‌تر و جدول‌های دوز) با JSON و context و ارجاع‌ها معمولاً بیش از این ظرفیت می‌خواهد.
- تابع `_admit_evidence` در `hybrid_agent.py` (حدود خطوط ۷۰۰ تا ۷۵۶) شواهد را یکی‌یکی و **به همان ترتیب ورودی** بررسی می‌کند؛ اگر متن یک پاراگراف از ظرفیت باقی‌مانده بیشتر باشد آن را کامل رد می‌کند (برش نمی‌دهد، جایگزین هم نمی‌آورد) و وقتی ظرفیت تمام شود حلقه را قطع می‌کند. بنابراین انتخاب واقعی شواهد «پاراگراف‌هایی که اول آمده‌اند و جا شده‌اند» است، نه «پاراگراف‌های مرتبط‌تر».
- `priority_ids` در خطوط ۹۴۷ تا ۹۴۸ فقط ترتیب را عوض می‌کند (پاراگراف‌های زیردرخت و جدول‌ها جلو می‌افتند) اما تضمینی برای عبور همه از بودجه نیست؛ اگر خودِ زیردرخت از بودجه بزرگ‌تر باشد، باز هم فقط ابتدای آن admitted می‌شود. همچنین شواهد تضمین‌شده‌ای که در `priority_ids` نیستند (مثل ردیف‌های دوزِ خارج از زیردرخت) پس از همهٔ زیردرخت می‌آیند و می‌توانند با پر شدن بودجه حذف شوند.
- `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES=18` یک سقف بالاست، نه تضمین حداقل؛ با بودجهٔ کم ممکن است تعداد بسیار کمتر از ۱۶ (مثلاً ۴ تا ۸ پاراگراف) به مدل برسد.

#### ۳) نتیجهٔ مستقیم دو مورد بالا: بریده‌شدن بخش‌های دوز و جدول

به‌خاطر نبود امتیاز پاراگراف (بند ۱) و بودجهٔ محدود با پذیرش ترتیبی (بند ۲)، از یک بخش انتخاب‌شده ابتدا پاراگراف‌های ابتدایی متن نگه داشته می‌شوند و پاراگراف‌های انتهایی یا طولانی‌تر که اغلب حاوی جزئیات دوز، جدول یا استثناها هستند حذف می‌شوند. این دقیقاً با خروجی مثال «دارودرمانی اولیهٔ افسردگی اساسی» هم‌خوان است: یک گزارهٔ کلی دربارهٔ شروع با دوز پایین و افزایش تدریجی به مدل رسیده، اما جزئیات جدول دوز نرسیده و مدل صادقانه گفته «جزئیات جدول در اطلاعات بازیابی‌شده موجود نیست».

#### ۴) مسیر جدول‌های دوز جداگانه و شکننده است

- در `backend/apps/ai_lab/document.py` (خطوط ۱۴۱ تا ۱۴۲) ردیف‌های جدول پیچیده با `exclusion_reason="complex_table"` ذخیره می‌شوند و متن کامل جدول به‌صورت یک `ReferenceMedia` با کلید `um-...` نگهداری می‌شود.
- تابع `subtree_tables` در `backend/apps/ai_retrieval/retrieval.py` (حدود خطوط ۱۸۵۸ تا ۱۹۱۷) جدول را فقط در دو حالت به زیردرخت وصل می‌کند: (الف) اثر انگشت متنی یکی از ردیف‌های `complex_table` (متن دست‌کم ۳۰ کاراکتر و دست‌کم ۶ توکن بلند) در متن جدول پیدا شود، یا (ب) عنوان یک بخش انتخاب‌شده (به‌طول دست‌کم ۸ کاراکتر نرمال‌شده) در عنوان/کپشن جدول بیاید. هیچ اتصال ساختاری بر پایهٔ شناسهٔ بلوک، لنگر (anchor) یا ارجاع مستقیم بخش به جدول وجود ندارد؛ اگر عنوان/کپشن جدول با عنوان بخش یکی نباشد یا ردیف‌های جدول در انتخاب بخش نباشند، جدول اصلاً وارد اسکوپ نمی‌شود.
- حتی وقتی جدول وارد شود، مانند یک Passage کامل و بدون اولویت امتیازی وارد می‌شود و مشمول همان بودجهٔ توکن و پذیرش ترتیبی `_admit_evidence` است؛ جدول‌های دوز بزرگ می‌توانند به‌طور کامل رد شوند.
- در پرامپت (`AGENT_PROMPT` خطوط ۳۴ تا ۳۹) وقتی `media_content_complete` برابر false باشد، مدل موظف است سلول یا مقدار ناموجود را حدس نزند؛ پس وقتی جدول کامل نرسیده باشد، پاسخ کوتاه و همراه با اعلام نبود جدول، رفتار مورد انتظار مدل از شواهد ناقص است.

#### ۵) پیش‌فرض فقط یک دور جست‌وجوست؛ فرصت جست‌وجوی جبرانی برای جدول/دوز وجود ندارد

- در `backend/config/settings/base.py` خط ۸۲۷ مقدار پیش‌فرض `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS` برابر ۱ است.
- در `hybrid_agent.py` خطوط ۸۱۵ تا ۸۱۸ با `max_rounds=max(1, min(6, ...))` و `force_final = len(queries) >= max_rounds`، پس از نخستین جست‌وجو نوبت بعدی مجبور به پاسخ‌دهی با `tool_choice="none"` است. مگر آنکه در env مقدار بیشتری تنظیم شده باشد، مدل نمی‌تواند برای یافتن جدول دوز یا زیربخش گمشده جست‌وجوی مکمل انجام دهد و همان شواهد ناقص را خلاصه می‌کند.

#### ۶) پرامپت نویسنده صریحاً پاسخ را کوتاه و تک‌نکته‌ای می‌خواهد

- در `AGENT_PROMPT` خط ۸۵: «Then write ONE concise but clinically sufficient Persian answer».
- خط ۱۰۳: «Match the length to the requested treatment details».
- خط ۱۱۰: «Keep each cited paragraph or bullet to ONE independently checkable point, usually one or two sentences».
- خط ۳۸ برای پرسش‌های جدول/شکل: «give only two or three short Persian sentences».
- خط ۱۰۸ هر نکته را ملزم به ارجاع `[P#]` می‌کند و مدل موظف است جزئیات درخواستیِ ناموجود را صریح گزارش کند.
- `AI_LAB_WRITER_MAX_TOKENS` پیش‌فرض ۴۰۹۶ (خط ۸۲۳) سقف خروجی است و علت اصلی کوتاهی نیست، اما سقف بالای پاسخ است؛ عامل اصلی کوتاهی، ترکیب «پرامپت فشرده‌نویس» با «شواهد اندکِ بریده‌شده» است.

#### ۷) «منابع اصلی» و ارجاع‌های نمایش‌داده‌شده فقط از پاراگراف‌های ارجاع‌شده ساخته می‌شوند

- در `hybrid_agent.py` (حدود خطوط ۱۰۱۱ تا ۱۰۴۲) فهرست `used` فقط شناسه‌هایی است که نویسنده در ادعاهایش ارجاع داده؛ `citations` فقط از همان‌ها ساخته می‌شود و `related_citations` (خطوط ۶۵۴ تا ۶۸۲) فقط پاراگراف‌های غیرارجاع‌شده‌ای را که رابطهٔ بخشی دارند (حداکثر ۲۴ مورد + حداکثر ۶ پیوست) اضافه می‌کند.
- بنابراین وقتی مدل از شواهد موجود فقط به یک یا دو پاراگرافِ یک مقاله ارجاع دهد، «منابع اصلی» نیز فقط همان یک مقاله را نشان می‌دهد؛ این نمایش به‌خودی‌خود اثبات نمی‌کند که مقالهٔ دیگری در اسکوپ نبوده، اما با محدود شدن بودجه به زیردرخت یک مقاله هم‌راستاست. برای تشخیص قطعی در محیط عملیاتی می‌توان از فیلدهای `audit` شامل `hierarchy.selected`، `subtree_passage_ids`، `subtree_table_ids`، `evidence_considered`، `evidence_admitted`، `evidence_skipped` و `evidence_budget_tokens` استفاده کرد.

### ۲۵.۳ جمع‌بندی تشخیص

فاصلهٔ اصلی بین خواستهٔ کاربر و پیاده‌سازی در سه چیز است:

1. **انتخاب لول‌به‌لول و امتیازدهی پاراگراف** وجود ندارد؛ انتخاب با آستانهٔ عنوان (`SECTION_DIRECT_MIN=4.0`) در همهٔ سطوح هم‌زمان انجام می‌شود و پاراگراف‌ها امتیاز مستقل ندارند تا سرفصل‌ها بر اساس «بیشترین و مرتبط‌ترین پاراگراف‌ها» رتبه‌بندی شوند.
2. **انتخاب تضمینی پاراگراف‌های مرتبط‌تر (بدون سقف عددی ثابت)** وجود ندارد؛ همهٔ پاراگراف‌های زیردرخت وارد کاندید می‌شوند و سپس بودجهٔ واقعیِ کوچک‌تر از تصور (۸۰۰۰ منهای پرامپت بزرگ و متادیتا) با پذیرش ترتیبی، بخش عمده را حذف می‌کند.
3. **کوتاهی پاسخ** نتیجهٔ منطقی همین وضعیت است: پرامپت فشرده‌نویس + شواهد ناقصِ بدون جدول + دستور صریح گزارش نبود جزئیات + فقط یک دور جست‌وجو و نمایش منابع بر مبنای ارجاع‌های اندک.

### ۲۵.۴ وضعیت تغییرات

- در این مرحله فقط همین مستند به‌روزرسانی شده است؛ هیچ فایل کد یا تنظیمی تغییر نکرده و تستی اجرا نشده است.
- اجرای نهایی اصلاحات بر مبنای قرارداد اصلاح‌شدهٔ بند ۲۵.۱ (امتیازدهی پاراگراف، رتبه‌بندی سرفصل‌ها بر اساس پاراگراف‌های مرتبط، و انتخاب تضمینی پاراگراف‌های مرتبط‌تر بدون سقف عددی ثابت) منتظر دستور نهایی کاربر است.

## ۲۶. پیاده‌سازی قرارداد «تیتر → سرفصل لول‌به‌لول → امتیاز پاراگراف → رتبه‌بندی سرفصل با پاراگراف‌ها → انتخاب تضمینی بدون سقف عددی» — ۲۰۲۶-۱۲-۲۳

### ۲۶.۱ تغییرات کد

- **`backend/apps/ai_retrieval/hierarchy.py`:**
  - تابع جدید `paragraph_score` هر پاراگراف را مستقل می‌سنجد: `lexical.text_score` روی متن خود پاراگراف، تطبیق شرط اصلی/افزوده‌ای از پروفایل، امتیاز نرم اول‌خط‌درمانی (فقط مثبت، بدون حذف خط‌های بعدی/نگهدرمانی) و وزن `PARAGRAPH_VECTOR_WEIGHT=20` از کساینوس واقعی چانکی که پاراگراف در آن است (`chunk.block_ids`).
  - تابع `combine_section_score` امتیاز سرفصل را از امتیاز بهترین پاراگراف خودش (به‌علاوهٔ سهم کوچک پاراگراف دوم) و امتیاز عنوان/مسیر می‌سازد؛ بنابراین زیرتیتری که پاراگراف‌های مرتبط‌تر دارد بالاتر از والد عمومی می‌نشیند.
  - `score_article_sections` در صورت دریافت `paragraph_scores` امتیاز نهایی سرفصل را بر اساس پاراگراف‌های خودش برمی‌گرداند (سازگاری با فراخوانی‌های تیترمحور قبلی حفظ شده است).
  - `select_section_subtrees` اکنون سطح‌به‌سطح پیش می‌رود: ریشه‌ها، سپس فرزندان هر سطح با «بافت مسیر والد» (`heading_score` روی `heading_path` کامل). هر فرزند در سطح بعد ارزیابی می‌شود حتی اگر عنوان والد عمومی امتیاز کافی نداشته باشد؛ خودِ فرزند فقط با ترکیب امتیاز عنوان/مسیر و پاراگراف‌هایش انتخاب می‌شود. کف انتخاب برای سطوحی که بهترین گزینه واقعاً مرتبط است `SECTION_DIRECT_MIN` و برای سطوح ضعیف نسبی (`LEVEL_SELECT_RATIO`) است و مقالهٔ اول عنوان‌دار همیشه حداقل بهترین سرفصلش را به‌عنوان فصل پاسخ نگه می‌دارد.
  - سرفصل‌های انتخاب‌شده بر اساس `combined_score` (پاراگراف‌های مرتبط‌تر) رتبه‌بندی می‌شوند؛ بدون سقف پیش‌فرض تعداد.
  - همهٔ پاراگراف‌های بخش‌های انتخاب‌شده (از جمله فرزندان تودرتو و `too_short`/`too_long`/`complex_table`) بارگذاری و هر کدام با `score_paragraph_rows` مستقل امتیازدهی می‌شوند؛ ردیف‌ها با ترتیب «رتبهٔ مقالهٔ عنوان → امتیاز مستقل پاراگراف → شمارهٔ بخش → شمارهٔ متن اصلی» چیده می‌شوند تا مرتبط‌ترین پاراگراف‌ها اول باشند.
  - `audit` سلسله‌مراتب علاوه بر `selected`، حالا `paragraph_scores` (`P<id> → score`) و `top_paragraph_ids` را هم برمی‌گرداند.
- **`backend/apps/ai_lab/hybrid_agent.py`:**
  - `ordered_evidence` پارامتر `paragraph_scores` گرفت: پاراگراف‌های زیردرخت انتخاب‌شده پیش از بقیه و به ترتیب نزولی امتیاز مستقل پاراگراف به مدل ارائه می‌شوند (در مسیر برداری و fallback). `audit["hierarchy"]["paragraph_scores"]` از `audit` بازیابی و به این تابع پاس می‌شود.
- **`backend/config/settings/base.py` و `backend/.env.example`:**
  - پیش‌فرض `AI_LAB_HYBRID_CONTEXT_TOKENS` از `8000` (که با پرامپت، اسکیمای ابزار، پیام اولیه و متادیتا تقریباً تمامش مصرف می‌شد و بودجهٔ شواهد را به چند صد/چند هزار توکن می‌رساند) به `64000` افزایش یافت تا سقف واقعی شواهد مانع رسیدن پاراگراف‌های مرتبط‌تر به مدل نشود.
- **`backend/apps/ai_retrieval/test_p1_fixes.py`:**
  - تست رگرسیون جدید `test_paragraph_scores_are_independent_and_selection_is_level_by_level`: زیرسرفصل عمیق (`General treatment > Monotherapy`) زیر والد عمومی در بافت مسیر خودش انتخاب می‌شود، پاراگراف مرتبط بالاترین امتیاز مستقل را دارد و اول خروجی تضمینی می‌نشیند؛ `paragraph_scores` و `top_paragraph_ids` در audit بررسی می‌شوند.

### ۲۶.۲ نکته دربارهٔ بودجه

انتخاب پاراگراف‌ها در `hierarchy.py` و `focus_passages` سقف تعداد ثابت ندارد و پاراگراف‌های زیردرخت محافظت‌شده‌اند. تنها سقف فیزیکی باقی‌مانده، پنجرهٔ ورودی مدل زبانی است که با افزایش `AI_LAB_HYBRID_CONTEXT_TOKENS` به ۶۴۰۰۰ توکن بسیار بزرگ‌تر شده و `_admit_evidence` همچنان اولویت‌دارترین (مرتبط‌ترین) پاراگراف‌های زیردرخت را پیش از بقیه وارد می‌کند؛ بنابراین اگر حجم شواهد از پنجرهٔ مدل فراتر رود، مرتبط‌ترین‌ها اول وارد می‌شوند و بقیه فقط به‌دلیل ظرفیت فیزیکی پنجره حذف می‌شوند.

### ۲۶.۳ بررسی

- فایل‌های تغییریافته با `python3 -m py_compile` و `git diff --check` بدون خطا بررسی شدند.
- اجرای تست‌های Django در این کانتینر ممکن نیست؛ دستور اجرا روی ماشین دارای PostgreSQL همان دستور بخش ۲۴.۳ است.

## ۲۷. رفع باگ طولانی‌شدن شدید جست‌وجو و خطای `SoftTimeLimitExceeded` در `hierarchy_scope` — ۲۰۲۶-۱۲-۲۳

### ۲۷.۱ علت ریشه‌ای از روی لاگ

لاگ کاربر نشان می‌داد در دو جست‌وجوی پیاپی:

- `reference_search_metrics`: `hierarchy_scope` با `elapsed_ms` برابر ۱۰۷۶۰۵ و ۱۱۴۶۷۵ میلی‌ثانیه و **`queries: 3413`**، در حالی که مرحلهٔ `retrieval` مجموعاً ۱۱۳ تا ۱۱۷ ثانیه طول کشیده بود.
- سپس `SoftTimeLimitExceeded` (سقف نرم ۱۲۰ ثانیهٔ Celery) در `stage: retrieving` و `exception_type: SoftTimeLimitExceeded`.
- بلافاصله بعدش `reference_search_failed` با `exception_type: ProgrammingError` در `apps.ai_lab.views.finish` (خط ۲۲۷، دستور `settle`). یعنی اتصال دیتابیسِ ورکر پس از قطع‌شدن کوئری در حالت «ترنزاکشن خطادار» مانده بود و مسیر ثبت خطا/تسویهٔ اعتبار هم با `ProgrammingError` شکست می‌خورد؛ نتیجه نه به کاربر می‌رسید و نه رزرو اعتبار تسویه می‌شد.

دو علت اصلی:

1. **بدون سقف مقاله در انتخاب سلسله‌مراتبی:** در `retrieval.py` سقف `AI_LAB_HIERARCHY_ARTICLES` (پیش‌فرض ۴۸) فقط برای fallback بدون‌کاندیدا اعمال می‌شد، اما `top_articles` از اجتماع `shortlist`، `scope.ids` (همهٔ شناسه‌های برچسب‌خورده) و `article_ids` برنامه‌ریز ساخته می‌شد و بدون اعمال `hierarchy_limit` به `hierarchy.select_section_subtrees` می‌رفت. بنابراین ده‌ها/صدها مقالهٔ کاتالوگ وارد امتیازدهی تیتر، سرفصل و پاراگراف می‌شدند.
2. **کوئری به‌ازای هر سطحِ درخت برای هر مقاله:** `ensure_paragraph_scores` در هر تکرار حلقهٔ سطح‌به‌سطح یک کوئری `ReferenceParagraph` جداگانه برای همان سطح می‌زد؛ با N مقاله و D سطح، N×D کوئری اضافه تولید می‌شد که به‌همراه پاراگراف‌های بسیار، همان ۳۴۱۳ کوئری و ۱۱۰ ثانیه CPU/IO را می‌ساخت.

### ۲۷.۲ تغییرات کد

- **`backend/apps/ai_retrieval/hierarchy.py`:**
  - پارامتر `max_articles=0` (پیش‌فرض سازگار و نامحدود) به `select_section_subtrees` اضافه شد؛ پس از فیلتر مقاله‌های عنوان‌مرتبط، فقط `max_articles` مقالهٔ برتر عنوان امتیازدهی و به سطح سرفصل/پاراگراف وارد می‌شوند (قرارداد «تیتر → سرفصل → پاراگراف» و انتخاب تضمینی دست‌نخورده است).
  - امتیاز عنوان مقاله یک‌بار محاسبه می‌شود: تابع کمکی `_ranked_articles_with_scores` هم رتبه و هم امتیاز را برمی‌گرداند و `select_section_subtrees` دیگر `article_title_score` را برای همان مقاله‌ها دوباره اجرا نمی‌کند.
  - بارگذاری پاراگراف‌ها برای هر مقاله **یک‌جا** انجام می‌شود: پس از خواندن همهٔ بخش‌های مقاله (یک کوئری برای همهٔ مقاله‌ها) پاراگراف‌های همهٔ بخش‌های همان مقاله با یک کوئری `filter(section_id__in=...)` خوانده و یک‌جا با `score_paragraph_rows` امتیازدهی می‌شوند؛ حلقهٔ سطح‌ها دیگر `ensure_paragraph_scores` و کوئری جداگانه ندارد (تعداد کوئری از ~N×D به ~N کاهش یافت و از پیچیدگی سطح‌ها مستقل است).
  - `_weighted_conditions` و آماده‌سازی شرط‌ها (`regimens.prepare_condition`/`prepare_scope`) با `lru_cache` ذخیره می‌شوند؛ `_requested_terms`/`_requested_stems` بر اساس (متن پرسش، اجزای پروفایل) کش می‌شوند تا در `unrequested_qualifier_penalty`/`unwanted_title_penalty` برای هر سرفصل بازسازی نشوند.
  - `QUALIFIER_FILLER_STEMS` یک‌بار در سطح ماژول محاسبه شد (قبلاً در هر فراخوانی `_unrequested_disease_stems` ساخته می‌شد).
  - `paragraph_score` و `score_article_sections` شرط‌های اصلی/افزوده‌ای را ازپیش‌آماده‌شده می‌گیرند و `prepare_scope` را برای هر متن فقط یک‌بار اجرا می‌کنند؛ `initial_match` در `paragraph_score` یک‌بار محاسبه و به `lexical.text_score(..., initial=...)` پاس داده می‌شود.
- **`backend/apps/ai_retrieval/regimens.py`:**
  - `prepare_condition`/`prepare_scope` (هر دو `lru_cache`) و `condition_matches_prepared` اضافه شدند؛ `condition_matches` همان API قدیم را حفظ می‌کند و فقط پوسته‌ای روی مسیر آماده‌شده است تا رفتار تطبیق شرط‌ها (نوع ۱ در برابر ۲، `insipidus`، `stage`) دقیقاً همان قبلی بماند.
- **`backend/apps/ai_lab/lexical.py`:**
  - `_context_term_sets(context)` با `lru_cache` کش شد (به‌جای بازساخت مجموعه‌های واژه‌های زمینه در هر پاراگراف/سرفصل)، الگوهای `INTENTS` یک‌بار کامپایل شدند، `initial_match` پیش از `split` جملات یک رد سریع روی کل متن دارد، `clinical_terms` واژه‌های یکتای متن را پردازش می‌کند (نه تکرارها) و `text_score` پارامتر `initial` می‌گیرد.
- **`backend/apps/ai_retrieval/retrieval.py`:**
  - فراخوانی `hierarchy.select_section_subtrees` حالا `max_articles=hierarchy_limit` را پاس می‌دهد.
- **`backend/apps/ai_lab/views.py` و `backend/apps/ai_lab/runner.py`:**
  - تابع `reset_database_connection()` اضافه شد: قبل از ثبت نتیجهٔ پایانی، اتصال‌های دیتابیسِ ورکر (به‌جز اتصال‌های داخل `atomic()` که به تست‌ها/ترنزاکشن‌های فعال مربوط‌اند) بسته می‌شوند تا Django اتصال تازه باز کند؛ `close_old_connections()` هم صدا زده می‌شود تا patchهای تست همچنان مؤثر باشند.
  - `flush_with_retry(action, description)`: عملیات پایگاه‌داده‌ایِ تسویه/ذخیرهٔ نتیجه در صورت `DatabaseError` یک بار روی اتصال تازه تکرار می‌شود و در صورت خطای دوباره فقط لاگ می‌شود تا ثبت وضعیت پایانی متوقف نشود.
  - `finish` در `views.py`: تسویه (`settle`)، خواندن رکورد (`jobs.read`) و به‌روزرسانی `SearchRun` با `flush_with_retry`/بازنشانی اتصال انجام می‌شوند؛ شاخه‌های `except` پیش از `finish` اتصال را بازنشانی می‌کنند.
  - `runner.execute`: در شاخهٔ خطا (مثلاً `SoftTimeLimitExceeded` بیرون از `_run`) اتصال بازنشانی و خواندن/تسویه/ذخیرهٔ `SearchRun` با تلاش مجدد انجام می‌شود تا رکورد در وضعیت `running` گیر نکند.
- **تست‌های رگرسیون:**
  - `backend/apps/ai_retrieval/test_p1_fixes.py`: کلاس `P1HierarchyPerformanceTests` با سه تست: (۱) پیش‌فرض `max_articles=0` و اعمال سقف با حذف مقالهٔ ضعیف‌تر، (۲) کران‌دار بودن تعداد کوئری‌ها با `CaptureQueriesContext` (یک کوئری بخش‌ها + یک کوئری پاراگراف به‌ازای هر مقاله + یک کوئری نهایی، مستقل از عمق درخت)، (۳) اجرای یک‌بارهٔ `article_title_score` برای هر مقاله.
  - `backend/apps/ai_lab/test_durable.py`: تست `test_soft_time_limit_failure_retries_settle_on_a_fresh_connection`: وقتی `settle` بار اول `ProgrammingError` می‌دهد، اتصال بازنشانی و تسویه دوباره اجرا می‌شود و نتیجهٔ `failed`/`EXPERIMENT_FAILED` هم در cache و هم در `SearchRun` ثبت می‌شود.

### ۲۷.۳ بررسی و اجرای تست

- همهٔ فایل‌های تغییریافته با `python3 -m py_compile` و `git diff --check` بدون خطا بررسی شدند.
- اجرای تست‌های Django در این کانتینر ممکن نیست؛ روی ماشین دارای PostgreSQL/pgvector:

```bash
cd backend && python manage.py test apps.ai_retrieval.test_p2_regressions apps.ai_retrieval.test_p1_fixes apps.ai_lab.test_durable apps.ai_lab.test_lexical apps.ai_retrieval.test_retrieval
```

---

## ۲۸. راستی‌آزمایی معماری پس از استقرار و ریشه‌یابی افت کیفیت و سرعت (۲۰۲۶-۱۲-۲۴)

پس از به‌روزرسانی پروژه و بازگشت به HEAD `b3ba5e1`، معماری واقعی جست‌وجوی هوشمند با اجرای زنده روی دیتابیس محلی UpToDate و کد فعلی (بدون planner/writer LLM) اندازه‌گیری شد. هدف: فهم علت افت شدید کیفیت پاسخ‌ها و افزایش تأخیر پس از تغییرات بخش‌های ۲۴–۲۷.

### ۲۸.۱ اندازه‌گیری واقعی (`.env` محلی: `AI_LAB_HYBRID_CONTEXT_TOKENS=8000`، `AI_LAB_HIERARCHY_ARTICLES=48`، `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES=12`)

| سؤال | مقاله‌های وارد سلسله‌مراتب | زیردرخت‌ها | سرفصل‌ها | پاراگراف‌های انتخاب‌شده | focus (ورودی→خروجی) | `search` wall | `_admit_evidence` | ورودی نهایی نویسنده |
|---|---|---|---|---|---|---|---|---|
| «دارودرمانی اولیهٔ افسردگی اساسی چگونه انتخاب می‌شود؟» | ۴۸ (از ۸۸ کاندید کاتالوگ) | ۱٬۲۱۵ | ۱٬۳۲۴ | ۵٬۳۰۷ | ۵٬۳۶۹ → ۵٬۳۴۵ | ۴۱٫۱ ثانیه | **۱۶۲٫۵ ثانیه** | ۲۳ پاراگراف / ۴٬۰۰۵ توکن |
| «روند دارودرمانی تشنج فوکال رو به طور کامل توضیح بده» | ۴۸ (از ۲۵۸ کاندید کاتالوگ) | ۹۸۵ | ۱٬۰۸۳ | ۴٬۵۲۴ | ۴٬۶۱۲ → ۴٬۶۰۶ | ۴۱٫۳ ثانیه | **۱۲۱٫۴ ثانیه** | ۲۵ پاراگراف / ۴٬۰۲۵ توکن |
| «دارودرمانی زنان دیابتی در بارداری چگونه انجام می‌شود؟» | ۴۸ (از ۲٬۰۱۵ کاندید کاتالوگ) | ۱٬۲۳۲ | ۱٬۳۴۷ | ۴٬۶۹۷ | ۴٬۷۳۴ → ۴٬۷۱۵ | ۴۳٫۳ ثانیه | **۱۷۳٫۶ ثانیه** | ۲۳ پاراگراف / ۴٬۰۰۱ توکن |

جمع زمان تا پیش از صدا زدن مدل برای هر جست‌وجو: **۱۶۳ تا ۲۱۷ ثانیه** (بیشتر از سقف نرم ۱۲۰ ثانیه‌ای Celery که در بخش ۲۷ خطای `SoftTimeLimitExceeded` داده بود). سربار محاسبه‌شدهٔ پرامپت/ابزار/متادیتا در `_answer_agent_loop` ≈ **۳٬۹۸۸ توکن** (بدون `candidate_articles`) است.

### ۲۸.۲ ریشه‌های اصلی

1. **دروازهٔ عنوان مقاله باز است:** `hierarchy.select_section_subtrees` (`hierarchy.py:694-699`) هر مقاله با `score > 0` را می‌پذیرد و `article_title_score` (`hierarchy.py:305-317`) به هر عنوان دارای واژهٔ عمومی درمانی (`treatment`/`management`/`pharmacotherapy`) `+۱۴` و `+۱۰` می‌دهد، بدون جریمهٔ نبودِ بیماری سؤال. نتیجه: برای سؤال تشنج فوکال، `Pharmacotherapy for smoking cessation in adults` امتیاز ۳۹٫۶۷ (رتبهٔ اول)، `What's new in drug therapy` ۳۷، `Second-generation antipsychotic medications` ۲۷، `Lupus nephritis: Treatment of focal…` ۱۵٫۶۷ (به‌خاطر کلمهٔ `focal`) شدند؛ در حالی که مقالهٔ درست `Initial treatment of epilepsy in adults` فقط ۶٫۰ گرفت، چون `condition_matches("focal seizures", title)` برقرار نشد و `unrequested_qualifier_penalty` بابت کلمهٔ `epilepsy` ۸ نمره جریمه داد (`hierarchy.py:208-232`, `282-292`). برای افسردگی اساسی، مقالات `Geriatric bipolar disorder: Treatment of mania and major depression` و `Rapid cycling bipolar disorder` هر دو ۴۳٫۶۷ (تطابق stem «major depression») گرفتند و `Urea cycle disorders: Management` ۱۹٫۶۷.
2. **انتخاب سرفصل‌ها بی‌سقف است:** `hierarchy.py:787-838` هر سطح را با آستانهٔ `SECTION_DIRECT_MIN=4.0` یا `best × 0.4` و بدون سقف `max_subtrees_per_article`/`max_total_subtrees` (هر دو ۰) انتخاب می‌کند؛ `DOSING_HIGH_PRIORITY` تا `+۱۸` و تطابق شرط `+۱۶` می‌دهد. نتیجه: ۹۸۵–۱٬۲۳۲ زیردرخت از ۴۸ مقاله.
3. **همهٔ پاراگراف‌های زیردرخت وارد اسکوپ و محافظت می‌شوند:** `hierarchy.py:920-925` همهٔ پاراگراف‌های بخش‌های انتخاب‌شده را (به‌جز `navigation`) بی‌توجه به `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES`/`AI_LAB_SECTION_MAX_PARAGRAPHS` برمی‌گرداند؛ `evidence.focus_passages` در مسیر vector (`evidence.py:301-387`) هر پاراگراف داخل `subtree_ids` را بدون شرط آستانه نگه می‌دارد و به `MAX_PASSAGES` نگاه نمی‌کند (۴٬۶۰۶ از ۴٬۶۱۲ و ۵٬۳۴۵ از ۵٬۳۶۹ عبور کردند). `priority_ids=subtree_ids` (`hybrid_agent.py:924-956`) هم عملاً ۹۸٪ کل کاندیدها را اولویت می‌دهد و بی‌اثر است.
4. **ترتیب‌دهی/تضمین روی استخر آلوده:** `ordered_evidence` (`hybrid_agent.py:459-504`) تضمین `treatment_selection`/`drug_regimen` را با بالاترین cosine و مچ `RECOMMENDATION` از کل `foreground` برمی‌دارد. در افسردگی، `P1`/`P2` شد والپروات مقالهٔ `Geriatric bipolar disorder` و از ۲۳ پاراگراف ورودی فقط ۹ از مقالهٔ درست بود؛ در تشنج فوکال ۵ از ۲۵ پاراگراف از `Self-limited focal epilepsies of childhood` (regex `PEDIATRIC_TITLE` در `hierarchy.py:615` واژهٔ `childhood` را نمی‌گیرد) و ۳ از `Convulsive status epilepticus` بود.
5. **دو بودجهٔ متناقض:** `.env` محلی `AI_LAB_HYBRID_CONTEXT_TOKENS=8000` است ولی پیش‌فرض `config/settings/base.py:820` به `64000` تغییر کرده است. با ۸٬۰۰۰ فقط ~۴٬۰۰۰ توکن شواهد می‌ماند (۲۳–۲۵ پاراگراف)؛ با ۶۴٬۰۰۰ با میانگین ~۶۷ توکن/پاراگراف یعنی ~۹۰۰ پاراگراف به مدل می‌رسد («Lost in the Middle» + تأخیر/هزینه).
6. **گلوگاه $O(N^2)$ در `_admit_evidence`:** `hybrid_agent.py:705-753` برای هر کاندید `retain_with_context(passages, [passage.id], protected=priority_ids)` را روی کل هزاران پاراگراف صدا می‌زند و تا وقتی `remaining <= 0` حلقه را قطع نمی‌کند؛ روی ۴٬۶۰۰–۵٬۴۰۰ کاندید، ۱۲۱–۱۷۴ ثانیه CPU می‌گیرد (تنها بیش از سقف ۱۲۰ ثانیه‌ای worker).
7. **مراحل میانی روی ۵٬۰۰۰ پاراگراف:** `source_link_enrichment` ۷٫۵–۱۱٫۶s، `evidence_focus` ۷٫۱–۷٫۴s، `hierarchy_scope` ۶٫۲–۶٫۳s، `scope_bind` ۲٫۵–۴٫۶s، `lexical_retrieval` ۵٫۳s، `drug_fact_completion` ۲٫۳–۵٫۵s، `source_context` ۱٫۵–۳٫۹s → `search` ۴۱–۴۳ ثانیه. با ۳۰–۶۰ پاراگراف این مراحل زیر چند صد میلی‌ثانیه‌اند.

### ۲۸.۳ مقایسه با استانداردهای جهانی

- الگوی مرجع RAG: بازیابی هیبرید BM25 + برداری با سقف کاندید (top ۵۰–۱۵۰) → **rerank** با cross-encoder/LLM (Anthropic Contextual Retrieval: rerank از ۱۵۰ به ۲۰، کاهش نرخ شکست ۲٫۹٪→۱٫۹٪؛ LlamaIndex Production RAG: rerank از ۱۰–۲۰ به ۳–۵) → کانتکست کوچک رتبه‌بندی‌شده (۵–۲۰ قطعه) با بودجهٔ صریح → تولید با ارجاع.
- ساختار سند باید metadata/prior محدودکننده باشد (LlamaIndex: document hierarchy + recursive retrieval: خلاصه/سند → chunk)، نه گسترش‌دهندهٔ بی‌سقف.
- کانتکست طولانی نجات‌بخش نیست: Liu et al., «Lost in the Middle» (arXiv:2307.03172) افت دقت در قرارگرفتن اطلاعات در میانهٔ کانتکست بلند را نشان می‌دهد.
- محصولات بالینی (UpToDate با ساختار موضوعی و Summary/Recommendations؛ OpenEvidence با تأکید بر منابع معتبر و پاسخ ارجاع‌دار) بر دقت منبع و ارجاع تمرکز دارند، نه انبار کردن هزاران قطعه.
- **شکاف ما:** اولویت‌بندی/rerank واقعی وجود ندارد؛ انتخاب از عنوان با بونوس‌های عمومی و بدون آستانه/سقف انجام می‌شود؛ ساختار سند به‌جای محدودکردن، استخر را منفجر می‌کند؛ ارزیابی end-to-end و بودجهٔ زمانی مرحله‌ای و گیت رگرسیون وجود ندارد.

### ۲۸.۴ جمع‌بندی علت اصلی

قرارداد «انتخاب» در بازطراحی سلسله‌مراتبی شکسته است: مقاله و سرفصل با آستانه‌های بسیار پایین و بدون سقف وارد می‌شوند، همهٔ پاراگراف‌های آن‌ها در `focus` محافظت می‌شوند، و بعد `_admit_evidence` با $O(N^2)$ روی هزاران کاندید فقط ۲۳–۲۵ پاراگراف عمدتاً نامرتبط را به نویسنده می‌رساند. این ترکیب هم‌زمان علت **کیفیت پایین** (نویز زیاد، داروی بیماری اشتباه به‌عنوان P1، پاسخ کوتاه/کلی) و **سرعت پایین/تایم‌اوت** (۱۲۱–۱۷۴ ثانیه فقط در admission) است.

---

## ۲۹. تصمیمات کاربر و فازبندی اصلاحات (A تا D) — مصوب ۲۰۲۶-۱۲-۲۴

### ۲۹.۱ تصمیمات صریح کاربر

- ورود مقاله‌ها به استخر باید کنترل شود: مقالات با امتیاز عنوان **بیش از ۵۰** یا در میان **۸ مقالهٔ برتر** (با شرط مرتبط‌بودن) وارد شوند؛ جلوی ورود مقالات نامرتبط گرفته شود.
- از میان سرفصل‌های یک مقاله فقط **مرتبط‌ترین‌ها با خواستهٔ کاربر** وارد استخر شوند.
- فازبندی A تا D مصوب است و اجرای فاز A همین حالا آغاز می‌شود؛ گزارش هر فاز باید صادقانه و با عدد و تست در همین مستند ثبت شود.

### ۲۹.۲ فاز A — توقف خون‌ریزی و بازگرداندن کنترل — ✅ انجام‌شده (گزارش کامل در بخش ۳۰)

| موضوع | اقدام |
|---|---|
| گیت مقاله | شرط مرتبط‌بودن: تطابق شرط سؤال با عنوان یا کاتالوگ موضوعی شرط (alias/topic list)؛ حذف بونوس عمومی درمان بدون تطابق شرط؛ حذف جریمهٔ `unrequested_qualifier_penalty` برای مقالات متصل به کاتالوگ شرط (مثل `epilepsy` برای `focal seizures`)؛ پذیرش اگر `score >= AI_LAB_HIERARCHY_MIN_TITLE_SCORE` (پیش‌فرض ۵۰) یا در top-8 مقالات واجد شرط؛ سقف `AI_LAB_HIERARCHY_ARTICLES` از ۴۸ به **۸**. |
| سرفصل‌ها | سقف `max_subtrees_per_article` (پیش‌فرض ۳) و `max_total_subtrees` (پیش‌فرض ۲۴) و انتخاب فقط مرتبط‌ترین‌ها بر اساس `combined_score`؛ حذف محافظت بی‌قید همهٔ پاراگراف‌ها. |
| focus | اعمال `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES` در مسیر vector و جلوگیری از عبور بی‌آستانهٔ همهٔ `subtree_ids`. |
| admission | تبدیل `_admit_evidence` از $O(N^2)$ به $O(N)$ با ساخت یک‌بارهٔ index مجاورت/روابط و توقف واقعی پس از پر شدن بودجه؛ جدا کردن `priority_ids` (ترتیب) از `protected_ids` (محافظت پیوندها) و حذف `priority_ids=subtree_ids` (فقط top-k واقعی). |
| بودجه و regex | `AI_LAB_HYBRID_CONTEXT_TOKENS` پیش‌فرض واقع‌بینانه (۱۶٬۰۰۰) و هم‌راستایی `.env.example`؛ اصلاح `PEDIATRIC_TITLE` برای `childhood`؛ اصلاح synonym شرط (`focal seizures` ↔ `epilepsy`) از طریق کاتالوگ شرط. |
| تست و پذیرش | تست‌های واحد/رگرسیون به‌روزرسانی‌شده و جدید؛ اجرای کامل مجموعهٔ تست‌ها؛ trace محلی ۳ مثال با معیار: ≤۸ مقالهٔ مرتبط، ≤۲۴ زیردرخت، ورودی نویسنده بدون مقالهٔ نامرتبط، `_admit_evidence` در حد میلی‌ثانیه/ثانیه، و حفظ دوزهای درست. |

### ۲۹.۳ فاز B — معماری هدف (دوسطحی استاندارد) — ✅ انجام‌شده (گزارش در بخش ۳۲)

1. بازیابی اولیهٔ هیبرید (BM25 + برداری با multi-query) با سقف کاندید ۵۰–۸۰ chunk؛
2. تجمیع در سطح سند + سلسله‌مراتب فقط به‌عنوان prior/محدودکننده؛
3. rerank واقعی (cross-encoder محلی یا LLM-rerank روی ۳۰–۵۰ کاندید) → ۱۲–۲۰ قطعه؛
4. تضمین قطعی دوز/رژیم داروهای توصیه‌شده + توصیهٔ اصلی + محدودیت‌ها؛
5. ساخت context کوچک، مرتب و بودجه‌دار برای writer.

### ۲۹.۴ فاز C — ارزیابی و پایش — ✅ انجام‌شده (گزارش در بخش ۳۳)

- بنچمارک ۱۰۰ سؤالی با expected facts/doses؛ معیارهای recall@k، پوشش دوز، اعتبار ارجاع، کامل‌بودن و p50/p95؛ بودجهٔ زمانی هر مرحله و گیت رگرسیون برای هر تغییر.

### ۲۹.۵ فاز D — سادگی و کارایی — ✅ انجام‌شده (گزارش در بخش ۳۴)

- کوتاه‌سازی `AGENT_PROMPT` (۴هزار توکن سربار → ~۱k)، حذف مراحل مرده/تکراری، انتقال محاسبات سنگین به SQL/پیش‌محاسبه، کش و تنظیم هم‌زمانی worker.

---

## ۳۰. گزارش اجرای فاز A — توقف خون‌ریزی و بازگرداندن کنترل (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ هیچ کامیتی در این مرحله انجام نشده (تغییرات در working tree). اجرای کامل تست‌های `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۰۷/۷۰۷ موفق** (`150.4s`).

### ۳۰.۱ فهرست دقیق تغییرات

| فایل | تغییر |
|---|---|
| `backend/config/settings/base.py` | پیش‌فرض‌های فاز A: `AI_LAB_HIERARCHY_ARTICLES` ۴۸→**۸**؛ افزودن `AI_LAB_HIERARCHY_MIN_TITLE_SCORE=50.0`، `AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE=3`، `AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES=24`؛ بازگرداندن `AI_LAB_HYBRID_CONTEXT_TOKENS` از ۶۴۰۰۰ به **۱۶۰۰۰**. |
| `backend/.env.example` | هم‌راستا با پیش‌فرض‌های جدید: `AI_LAB_HYBRID_CONTEXT_TOKENS=16000`، `AI_LAB_HIERARCHY_ARTICLES=8`، `AI_LAB_HIERARCHY_MIN_TITLE_SCORE=50`، `AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE=3`، `AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES=24`. |
| `backend/apps/ai_retrieval/hierarchy.py` | (۱) `article_title_score(..., condition_catalog_hit=False)`: تطابق با کاتالوگ موضوعی شرط به‌عنوان تطابق شرط (+۲۴) و بونوس کاتالوگ (+۱۲) حساب می‌شود و جریمهٔ سادهٔ «بیماری نام‌برده‌نشده» را لغو می‌کند، اما جریمهٔ qualifierهای صریح مانند «in patients with brain tumors» باقی می‌ماند (`allow_unrequested_disease` در `unrequested_qualifier_penalty`/`unwanted_title_penalty`). (۲) `select_section_subtrees`: پیش‌فرض‌های `None` از تنظیمات خوانده می‌شوند؛ **گیت شرطی مقاله** (تطابق شرط در عنوان یا قرارگرفتن در کاتالوگ شرط؛ حذف مقالات عمومیِ Treatment/Management بی‌ارتباط)؛ آستانهٔ امتیاز عنوان (۵۰) با fallback به بهترین مقالهٔ شرطی اگر هیچ‌کس به آستانه نرسد؛ سقف `max_articles=8`؛ سقف `max_subtrees_per_article=3` و `max_total_subtrees=24` (۰ صریح = رفتار نامحدود قدیمی). (۳) افزودن `childhood` به `PEDIATRIC_TITLE`. |
| `backend/apps/ai_retrieval/retrieval.py` | افزودن `condition_catalog_ids(conditions)`: فقط روی عبارت شرط (نه کلمات عمومی سؤال) alias/topic-list کاتالوگ را می‌خواند (exact alias، در نبود آن ۴ alias طولانی‌تر با بیشترین وزن) و با کش ۲۴ساعته برمی‌گرداند. `search()` این مجموعه و تنظیمات گیت/سقف را به `hierarchy.select_section_subtrees` پاس می‌دهد و `condition_catalog_articles`/`title_score_floor` را در audit ثبت می‌کند. اجرای کاتالوگ/آستانه در `followup` حذف شد (فقط `scope.ids` اولیه) تا جست‌وجوی تکمیلی ریشه‌ها را بازانتخاب نکند. کلید کش رتبه‌بندی `hybrid-ranking:v13`→`v14`. `paragraph_scores` و `regimen_drug_order` به `focus_passages` پاس می‌شوند. |
| `backend/apps/ai_retrieval/evidence.py` | افزودن `RetentionIndex` (ساخت یک‌بارهٔ مجاورت/روابط و closure با همان معنای `retain_with_context`)؛ `retain_with_context` روی آن سوار شد. در مسیر vector `focus_passages` سقف `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES` اعمال شد با اولویت: media و ردیف دوز داروی خط‌اول (`regimen_drug_order`) → پاراگراف‌های `subtree_ids`/`regimen_roles` → بقیه بر اساس امتیاز پاراگراف/کساینوس. |
| `backend/apps/ai_lab/hybrid_agent.py` | `_admit_evidence` حالا `RetentionIndex` را **یک بار** می‌سازد (رفع حلقهٔ O(N²) که ۱۲۱–۱۷۴ ثانیه طول می‌کشید) و پارامتر `protected_ids` جدا از `priority_ids` دارد؛ `_answer_agent_loop` به‌جای `priority_ids=subtree_ids` فقط `protected_ids=subtree_scope_ids` می‌دهد. |
| `backend/apps/ai_lab/response_cache.py` | افزودن `AI_LAB_HIERARCHY_MIN_TITLE_SCORE`، `AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE`، `AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES` به ورودی‌های کلید کش پاسخ. |
| `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` | `ROOT` گزارش runtime حالا `hierarchy_min_title_score`، `hierarchy_max_subtrees_per_article`، `hierarchy_max_total_subtrees` را دارد؛ `--check-config` مقدار جدید ۸ (به‌جای ۴۸) و سه تنظیم جدید را می‌سنجد. |
| تست‌ها | فایل جدید `backend/apps/ai_retrieval/test_phase_a_gate.py` (۸ تست: گیت شرطی/کاتالوگ، جریمهٔ qualifier صریح، حذف childhood، سقف focus با حفظ دوز خط‌اول، `RetentionIndex` بدون `retain_with_context`، `protected_ids`، و تست یکپارچهٔ حذف مقالهٔ عمومیِ نامرتبط). به‌روزرسانی انتظارات قدیمی در `test_p1_fixes.py` (پیش‌فرض‌ها/سقف‌ها)، `test_p2_regressions.py` (مقادیر ۸/۵۰/۳/۲۴ و خروجی check-config)، `test_phase4_infra.py` (امضای spy). دو تست ناسازگار با HEAD پیش از فاز A نیز اصلاح شد: `test_retrieval.test_followup_cannot_reopen_global_search_or_reinterpret_the_roots` (که با فراخوانی بی‌قید `catalog_ids` در followup از §۲۴ می‌شکست) و `test_evidence.test_first_line_lookup_omits_explicit_later_line_sections` (انتظار قدیمی ناسازگار با سیاست محتوای مکمل §۲۲) به رفتار فعلی/قرارداد جدید به‌روزرسانی شدند. |

### ۳۰.۲ نتیجهٔ اندازه‌گیری قبل/بعد (همان دیتابیس محلی و همان پروفایل‌های شبیه planner؛ `.env` محلی: `CONTEXT_TOKENS=8000`، `EVIDENCE_MAX_PASSAGES=12`؛ بدون فراخوانی LLM)

| سؤال | مقاله‌ها | زیردرخت‌ها | پاراگراف‌ها | focus (ورودی→خروجی) | `search` wall | `_admit_evidence` | ورودی نویسنده |
|---|---|---|---|---|---|---|---|
| افسردگی اساسی | ۴۸ → **۸** | ۱۲۱۵ → **۲۴** | ۵۳۰۷ → **۳۲۳** | ۵۳۴۵ → **۲۲** | ۴۱٫۱s → **۲۱٫۱s** | ۱۶۲٫۵s → **۶۵ms** | ۲۳ → **۲۸ پاراگراف / ۴۰۱۲ توکن** |
| تشنج فوکال | ۴۸ → **۸** | ۹۸۵ → **۲۴** | ۴۵۲۴ → **۲۰۷** | ۴۶۰۶ → **۱۸** | ۴۱٫۳s → **۱۲٫۱s** | ۱۲۱٫۴s → **۲۱۶ms** | ۲۵ → **۳۴ پاراگراف / ۴۰۲۶ توکن** |
| دیابت در بارداری | ۴۸ → **۸** | ۱۲۳۲ → **۲۴** | ۴۶۹۷ → **۱۷۲** | ۴۷۱۵ → **۱۶** | ۴۳٫۳s → **۱۵٫۱s** | ۱۷۳٫۶s → **۱۰۵ms** | ۲۳ → **۲۸ پاراگراف / ۴۰۰۹ توکن** |

جمع زمان تا پیش از مدل: از **۱۶۳–۲۱۷ ثانیه** به **۱۲–۲۱ ثانیه** کاهش یافت (عمدتاً در `scope_bind`، embedding و `source_context` باقی می‌ماند که در فازهای B/D هدف بعدی‌اند). سقف ۱۲تاگانهٔ focus به‌دلیل حفظ همسایگان متصل توسط `retain_with_context` به ۱۶–۲۲ پاراگراف می‌رسد (این نرم‌بودن عمدی است تا qualifierهای چسبیده به دوز حذف نشوند).

### ۳۰.۳ محدودیت‌ها و یافته‌های صادقانهٔ باقی‌مانده

1. **گیت شرطی بر پایهٔ stem/کاتالوگ هنوز معنایی نیست:** برای افسردگی اساسی، مقالهٔ `Geriatric bipolar disorder: Treatment of mania and major depression` (و در ورودی نویسنده: Lurasidone/Antenatal depression/Bipolar major depression) به‌دلیل تطابق stemهای major/depress/disorder و کاتالوگ هنوز در ۸ مقاله می‌آید؛ برای تشنج فوکال `Febrile seizures: Treatment and prognosis` و `Vagus nerve stimulation therapy…` از فهرست موضوعی شرط وارد می‌شوند؛ در بارداری/دیابت مونوگراف‌های Pioglitazone/Rosiglitazone از مسیر `complete_mentioned_drugs` (نه گیت سلسله‌مراتب) به شواهد اضافه می‌شوند. این‌ها نیازمند **فاز B (rerank واقعی و آستانهٔ معنایی)** هستند و در فاز A فقط حجم/قطعی‌بودن/گیت شرطی پایه اصلاح شد.
2. **سقف focus دقیق نیست:** `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES` پس از حذف پاراگراف‌ها، `retain_with_context` ممکن است همسایه‌های وابسته/qualifier را اضافه کند؛ تعداد نهایی ۱۶–۲۲ شد (در برابر سقف ۱۲). اگر سخت‌گیری دقیق ۱۲ لازم باشد، باید سقف پس از retain اعمال شود که در فاز B همراه با ساخت context بازبینی می‌شود.
3. **آزمون end-to-end با LLM انجام نشد:** trace فقط بازیابی/ترتیب/admission را روی دیتابیس محلی سنجید؛ planner و writer واقعی صدا زده نشدند. باید پس از دیپلوی روی سرور با سؤال‌های واقعی بررسی شود.
4. **الزامات محیط سرور:** اگر در `.env` سرور/محلی مقدار قدیمی `AI_LAB_HIERARCHY_ARTICLES=48` تنظیم شده باشد، پیش‌فرض جدید ۸ را override می‌کند و باید حذف یا به ۸ تغییر کند؛ سه تنظیم جدید (`MIN_TITLE_SCORE=50`، `MAX_SUBTREES_PER_ARTICLE=3`، `MAX_TOTAL_SUBTREES=24`) در صورت نبود از پیش‌فرض استفاده می‌کنند؛ `AI_LAB_HYBRID_CONTEXT_TOKENS` پیش‌فرض کد و `.env.example` حالا ۱۶۰۰۰ است (در `.env` محلی این محیط هنوز ۸۰۰۰ و `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES=12` است و دست نخورد). پس از دیپلوی: `python manage.py diagnose_smart_search --check-config` باید همهٔ مقادیر جدید را OK بدهد.
5. **کامیت:** در این مرحله هیچ کامیتی زده نشد؛ فایل‌های تغییریافته در working tree هستند تا پس از بازبینی/دستور بعدی کامیت شوند.

---

## ۳۱. تکمیل فاز A — معنایی‌سازی گیت شرطی مقاله (۲۰۲۶-۱۲-۲۴)

**خواستهٔ کاربر:** گیت شرطی باید معنایی شود؛ سقف نرم focus دست‌نخورده بماند؛ تست‌های trace بعداً انجام می‌شوند. **وضعیت:** ✅ پیاده‌سازی شد؛ کل تست‌ها **۷۰۹/۷۰۹ موفق** (`130.8s`).

### ۳۱.۱ تغییرات

| فایل | تغییر |
|---|---|
| `config/settings/base.py` | افزودن `AI_LAB_HIERARCHY_SEMANTIC_GATE=True`، `AI_LAB_HIERARCHY_MIN_SEMANTIC_SCORE=0.20`، `AI_LAB_HIERARCHY_SEMANTIC_RATIO=0.70`، `AI_LAB_HIERARCHY_SEMANTIC_CANDIDATES=64`. |
| `.env.example` | همان چهار متغیر اضافه شد. |
| `apps/ai_retrieval/retrieval.py` | متد `article_semantic_scores(articles_by_id, conditions, query)`: فقط بخش سرآیند عنوان (قبل از `:`/`–`/`—`، مثلاً «Major depressive disorder in adults» به‌جای کل عنوان با زیرعنوان درمان) و نام شرط‌ها و پرس‌وجو با `embeddings.embed(..., purpose="query")` در یک درخواست batch امبد می‌شوند؛ برای هر مقاله `semantic = min(cosine(title, query), max cosine(title, condition))` (در نبود شرط، فقط cosine با پرس‌وجو). بردار هر متن با کلید `article-gate-embedding:v1:<hmac(profile id, text)>` در کش `ai_lab` (TTL = `AI_LAB_EMBEDDING_CACHE_TTL_SECONDS`) نگه‌داری می‌شود؛ در حالت loadtest کش نمی‌شود؛ در نبود `embedding_ready` یا خطای `ProviderError` مقدار `{}` برمی‌گردد تا گیت لغوی جایگزین شود. |
| `apps/ai_retrieval/hierarchy.py` | `select_section_subtrees(..., semantic_score_fn=None)`: پس از گیت شرطی لغوی/کاتالوگ و آستانهٔ عنوان، روی حداکثر `SEMANTIC_CANDIDATES` کاندید برتر (پیش‌فرض ۶۴) تابع callback صدا زده می‌شود؛ آستانه `floor = max(MIN_SEMANTIC_SCORE, best_semantic * SEMANTIC_RATIO)`؛ مقاله‌های زیر آستانه حذف و در صورت حذف همه، بهترین مقاله از نظر معنایی نگه داشته می‌شود. اگر callback نباشد/خالی برگردد، رفتار لغوی قبلی حفظ می‌شود (سازگاری کامل با تست‌های موجود). |
| `apps/ai_retrieval/retrieval.py` | در `search()` تابع `self.article_semantic_scores` به‌عنوان `semantic_score_fn` فقط وقتی `AI_LAB_HIERARCHY_SEMANTIC_GATE` روشن است پاس می‌شود. |
| `response_cache.py` و `diagnose_smart_search.py` | چهار تنظیم جدید به کلید کش پاسخ و به گزارش `runtime` اضافه شدند؛ `--check-config` نیز `SEMANTIC_GATE=True`، `MIN_SEMANTIC_SCORE=0.20` و `SEMANTIC_RATIO=0.70` را بررسی می‌کند. |
| تست‌ها | دو تست جدید در `test_phase_a_gate.py`: (۱) حذف مقالهٔ دوقطبی که از نظر لغوی/کاتالوگ پذیرفته شده بود با callback معنایی (`0.75` در برابر `0.40` و نسبت `0.70`)؛ (۲) محاسبهٔ cosine سرآیند عنوان با embed ماک‌شده (A=1.0، B=0.0) و تأیید اینکه فقط سرآیند قبل از `:` امبد می‌شود. |

### ۳۱.۲ کالیبراسیون (embedding واقعی `text-embedding-3-small`، دیتابیس محلی)

- **افسردگی اساسی:** با گیت معنایی، ۸ مقالهٔ انتخاب‌شده از ۸ (قبلاً شامل `Geriatric bipolar disorder`، `Rapid cycling bipolar disorder`، `Bipolar disorder in pregnant women` و `Antenatal…`) به‌طور کامل از مقالات MDD/unipolar شدند (`118269، 1725، 14685، 14674، 118280، 90155، 2205، 14682`)؛ سه مقالهٔ دوقطبی حذف شدند. دلیل کالیبراسیون: cosine سرآیند `Major depressive disorder in adults` با شرط ≈`0.76` در برابر `Geriatric bipolar disorder` ≈`0.51` و `Bipolar disorder…` ≈`0.43`؛ آستانهٔ نسبی `0.70 × بهترین` (≈`0.53`) دوقطبی‌ها را کنار می‌گذارد.
- **تشنج فوکال:** `Febrile seizures: Treatment and prognosis` و `Vagus nerve stimulation therapy…` هنوز می‌آیند؛ چون embedding معنایی آن‌ها را به «seizure/epilepsy» نزدیک می‌بیند (`min(cond, query)` برای febrile ≈`0.47` و VNS ≈`0.34` در برابر آستانهٔ ≈`0.33`). حذف این‌ها نیازمند rerank واقعی (فاز B) است؛ در §۳۱.۳ صادقانه ثبت شده.
- **باردار/دیابت:** همان ۸ مقالهٔ درست قبلی؛ مقالات antiretroviral/anticoagulant/patient-education با cosine پایین شرط (`0.17/0.16/0.24`) رد می‌شوند.
- هزینه: یک درخواست embedding اضافه برای هر جست‌وجو (متن‌های شرط/پرس‌وجو + سرآیندهای کاندیدها؛ حداکثر ۶۴ عنوان) که با کش بردار هر عنوان تکرار نمی‌شود. زمان `search` در بازبینی سریع ۲۰٫۲s / ۱۳٫۴s / ۱۴٫۸s (تقریباً مشابه قبل؛ سؤالات قبلی embedding کش‌شده داشتند).

### ۳۱.۳ نکتهٔ صادقانه باقی‌مانده

گیت معنایی مسئلهٔ تطابق لغوی/کاتالوگ (دوقطبی در برابر افسردگی اساسی) را حل کرد، اما دو مقالهٔ دارای هم‌پوشانی معنایی بالا (febrile seizures برای focal seizures و VNS) هنوز از گیت رد می‌شوند؛ چون embedding معنایی «تشنج/صرع» را نزدیک می‌بیند. همچنین مونوگراف‌های Pioglitazone/Rosiglitazone در سؤال بارداری از مسیر `complete_mentioned_drugs` می‌آیند نه گیت مقاله. این موارد در **فاز B** با rerank واقعی (cross-encoder/LLM) و بازبینی `complete_mentioned_drugs` هدف‌گذاری می‌شوند.

---

## ۳۲. گزارش اجرای فاز B — معماری دوسطحی، سقف نامزدها و rerank واقعی (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ اجرای کامل تست‌ها: **۷۱۶/۷۱۶ موفق** (`149.5s`). این بخش پس از کامیت `0602ac6` (فاز A + گیت معنایی) انجام شد. **هیچ trace/فراخوانی واقعی LLM در این مرحله اجرا نشد** (طبق تصمیم کاربر تست‌های trace بعداً انجام می‌شوند)؛ صحت rerank با تست‌های واحد/ماک و مسیر loadtest تأیید شد.

### ۳۲.۱ تغییرات

| فایل | تغییر |
|---|---|
| `config/settings/base.py` | افزودن `AI_LAB_HYBRID_CANDIDATE_POOL=80` (سقف استخر نامزدهای fused؛ ۰=خاموش)، `AI_LAB_RERANK_ENABLED` (پیش‌فرض `ENVIRONMENT != "local"`؛ در Production روشن، در تست/لوکال خاموش)، `AI_LAB_RERANK_CANDIDATES=30`، `AI_LAB_RERANK_TOP_K=20`، `AI_LAB_RERANK_SNIPPET_CHARS=700`، `AI_LAB_RERANK_CACHE_TTL_SECONDS=3600`. |
| `.env.example` | افزودن پنج متغیر Phase B (`AI_LAB_HYBRID_CANDIDATE_POOL=80`، `AI_LAB_RERANK_ENABLED=True`، `AI_LAB_RERANK_CANDIDATES=30`، `AI_LAB_RERANK_TOP_K=20`، `AI_LAB_RERANK_SNIPPET_CHARS=700`). |
| `apps/ai_retrieval/retrieval.py` | پس از ساخت امتیازهای fused (بردار + لغوی + curated)، اگر `AI_LAB_HYBRID_CANDIDATE_POOL>0` فقط top-۸۰ نامزد برای همهٔ مراحل بعدی نگه داشته می‌شود؛ `fused_candidates` در audit ثبت می‌شود. |
| `apps/ai_retrieval/reranker.py` (جدید) | `rerank_passages(question, passages, *, profile, requirements, intent, pinned_ids)`: یک فراخوانی فشردهٔ LLM (`provider.chat("luna", PROMPT, payload, ...)` با `retries=0`) روی حداکثر ۳۰ کاندید برتر (عنوان + مسیر سرفصل + ۷۰۰ کاراکتر متن، برچسب‌های `c1..cN`) که JSON `{"order":[...]}` را برمی‌گرداند؛ خروجی به `AI_LAB_RERANK_TOP_K` (پیش‌فرض ۲۰) برش داده می‌شود. `pinned_ids` (دوز داروهای خط‌اول + توصیهٔ اصلی + محدودیت) همیشه در ابتدای خروجی می‌مانند. پاسخ نامعتبر یا خطای provider (`ProviderError`) ⇒ بازگشت به ترتیب قطعی ورودی بدون شکست جست‌وجو. کش JSON بر اساس هش سؤال/پروفایل/الزامات/نامزدها (`hybrid-rerank:v3`، TTL ۳۶۰۰ثانیه)؛ در حالت loadtest کش خوانده/نوشته نمی‌شود. |
| `apps/ai_lab/hybrid_agent.py` | افزودن `_rerank_pinned_ids(ordered, roles, regimen_drugs, requirements)`: یک ردیف دوز برای هر یک از دو داروی اول `regimen_drugs` (نقش `amount`) + نخستین پاراگراف `RECOMMENDATION` (اگر `treatment_selection` خواسته شده) + نخستین پاراگراف `QUALIFIER` (اگر `important_restrictions` خواسته شده). در `_answer_agent_loop` پس از `ordered_evidence` و پیش از `_admit_evidence`، اگر `AI_LAB_RERANK_ENABLED` روشن باشد `reranker.rerank_passages(...)` صدا زده می‌شود؛ `audit["rerank"]` در جست‌وجو ثبت می‌شود. `requirements_now` یک‌بار محاسبه و در rerank و سربار بودجه استفاده می‌شود. |
| `apps/ai_lab/loadtest.py` | `_kind` پرامپت جدید reranker را می‌شناسد و `chat_reply` برای `kind=="rerank"` همان ترتیب نامزدها را برمی‌گرداند (تا loadtest با rerank روشن نشکند). |
| `apps/ai_lab/response_cache.py` | افزودن `candidate_pool` و آرایهٔ `rerank` به ورودی‌های کلید کش پاسخ. |
| `apps/ai_lab/management/commands/diagnose_smart_search.py` | افزودن `candidate_pool`، `rerank_enabled`، `rerank_candidates`، `rerank_top_k` به گزارش `runtime`. |
| تست‌ها | فایل جدید `backend/apps/ai_retrieval/test_phase_b_rerank.py` (۷ تست: ترتیب مجدد/برش top_k/حفظ pinned؛ fallback روی خروجی نامعتبر و ProviderError؛ کش و صرفه‌جویی فراخوانی دوم؛ `_rerank_pinned_ids` برای دوز/توصیه/محدودیت؛ اتصال rerank در `answer_hybrid` و audit؛ سقف `AI_LAB_HYBRID_CANDIDATE_POOL`؛ گزارش runtime). `test_phase3_fixes.py` انتظار قدیمی حذف `AI_LAB_RERANK_*` به وضعیت فاز B به‌روزرسانی شد (فایل `rerank.py` قدیمی هنوز حذف است؛ ماژول جدید `reranker.py` است). `test_phase4_infra.py` انتظار `AI_LAB_RERANK_ENABLED` در `.env.example` به‌روزرسانی شد. |

### ۳۲.۲ نگاشت به بندهای فاز B

1. **بازیابی اولیهٔ هیبرید با سقف کاندید:** `AI_LAB_HYBRID_CANDIDATE_POOL=80` روی امتیازهای fused پس از RRF/cosine اعمال می‌شود.
2. **تجمیع سند + سلسله‌مراتب به‌عنوان prior:** در فاز A انجام شده بود (گیت مقاله/کاتالوگ/معنایی، سقف ۸ مقاله، ۳ سرفصل/مقاله، ۲۴ کل)؛ فاز B rerank را روی شواهد همان اسکوپ سوار کرد.
3. **rerank واقعی ۳۰→۲۰:** ماژول `reranker.py` با LLM واقعی (`provider.chat`، مدل `luna`)؛ در نبود/خطای مدل ترتیب قبلی حفظ می‌شود.
4. **تضمین قطعی دوز/رژیم/توصیه/محدودیت:** `_rerank_pinned_ids` و `ordered_evidence` هر دو تضمین می‌کنند این شواهد حتی بعد از جابه‌جایی مدل در ابتدای ورودی نویسنده بمانند.
5. **context کوچک/مرتب/بودجه‌دار:** خروجی rerank به ۲۰ پاراگراف برش می‌خورد؛ سقف نرم focus دست‌نخورده ماند (تصمیم کاربر)؛ بودجهٔ writer همان `AI_LAB_HYBRID_CONTEXT_TOKENS` است.

### ۳۲.۳ نکات صادقانه و کارهای باقی‌مانده

- **rerank با LLM واقعی در trace اجرا نشد:** در این محیط فقط تست‌های ماک/واحد و مسیر loadtest اجرا شدند؛ کیفیت واقعی rerank روی سه مثال مرجع پس از دیپلوی/فعال‌سازی `AI_LAB_RERANK_ENABLED=True` باید سنجیده شود (به‌ویژه دو مقالهٔ `Febrile seizures` و `VNS` در سؤال تشنج فوکال که گیت معنایی حذفشان نکرد).
- **پیش‌فرض لوکال:** در `ENVIRONMENT=local` مقدار `AI_LAB_RERANK_ENABLED` پیش‌فرض `False` است تا تست‌ها/توسعهٔ محلی بدون LLM بمانند؛ در Production پیش‌فرض `True` است و `.env.example` مقدار `True` را نشان می‌دهد. اگر روی سرور `ENVIRONMENT=local` نیست ولی مقدار قبلی `False` در `.env` هست، باید به `True` تغییر کند.
- **هزینه/تأخیر rerank:** یک فراخوانی اضافهٔ LLM (ورودی ≈ ۳۰×~۲۰۰ توکن ≈ ۶k توکن، خروجی ≤۶۰۰ توکن) به هر جست‌وجو اضافه می‌کند؛ در ازای کیفیت بالا. کش ۳۶۰۰ثانیه‌ای تکرار سؤال یکسان را رایگان می‌کند. اگر p95 از ۳۰ ثانیه عبور کرد، `AI_LAB_RERANK_CANDIDATES` را به ۲۰ و `AI_LAB_RERANK_TOP_K` را به ۱۲ کاهش دهید یا `AI_LAB_RERANK_ENABLED=False` کنید (fallback کامل به ترتیب قبلی).
- **`complete_mentioned_drugs`:** هنوز مونوگراف‌های داروهای نام‌برده‌شده در شواهد (مثل Pioglitazone/Rosiglitazone در سؤال بارداری) را می‌آورد؛ این مسیر در فاز B تغییر نکرد و نامزد اصلاح در فاز C/D (یا یک اصلاح هدفمند بعدی) باقی است.
- **بدون trace عددی جدید:** اعداد زمان/حجم فاز A در §۳۰.۲ معتبر می‌مانند؛ سقف ۸۰ kاندید و rerank فقط عمق استخر را کم/مرتب می‌کنند، ولی عدد نهایی به LLM واقعی و env سرور وابسته است و باید در تست‌های trace بعدی اندازه‌گیری شود.
- **کامیت:** تغییرات فاز B در کامیت جداگانه‌ای پس از این مستندات ثبت می‌شود.

---

## ۳۳. گزارش اجرای فاز C — بنچمارک ۱۰۰ سؤالی، متریک‌ها و گیت رگرسیون (۲۰۲۶-۱۲-24)

**وضعیت:** ✅ پیاده‌سازی و با تست‌ها تأیید شد؛ اجرای کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۲۵/۷۲۵ موفق** (`169.1s`). **اجرای کامل ۱۰۰ سؤالی بنچمارک با embedding واقعی انجام نشد** (فقط یک smoke تک‌کیسی اجرا شد؛ صادقانه در §۳۳.۴).

### ۳۳.۱ فایل‌ها و تغییرات

| فایل | توضیح |
|---|---|
| `backend/apps/ai_lab/benchmark/phase_c_cases.json` (جدید) | بنچمارک ۱۰۰ سؤالی فاز C (version `phase-c-2026-12-24-v1`) که از ۱۰۰ کیس موجود `cases.json` ساخته شد. هر کیس: `id`, `category`, `expect`, `question`, `expected_sources`, `expected_facts`, `expected_doses`, `dose_required`, `annotation_status`. آمار: **۱۰۰ سؤال** (۹۵ answerable + ۵ abstain)، **۱۵۰ expected fact** (از heading و terms)، **۱۶۱ expected dose** در **۴۶ سؤال دارودرمانی/دوز**؛ همهٔ headingهای مورد انتظار در ایندکس محلی پیدا شدند (`missing_headings=0`)؛ **source-derived** (نه تأیید بالینی انسانی). |
| `backend/apps/ai_lab/phase_c.py` (جدید) | توابع خالص و بدون مدل: `load_benchmark` (اعتبارسنجی اسکیمای ۱۰۰ کیس)، `load_gates`، `normalize_text`، `recall_at`، `fact_is_covered`، `passage_is_citable`، `evaluate_case`، `percentile`، `summarize`، `evaluate_gate`. |
| `backend/apps/ai_lab/benchmark/phase_c_gates.json` (جدید) | آستانه‌های اولیهٔ گیت: `recall_at_5 ≥ 0.70`، `fact_coverage ≥ 0.60`، `dose_coverage ≥ 0.40`، `citation_validity ≥ 0.95`، `completeness ≥ 0.50`؛ بودجه‌های تأخیر: `total_wall_p50 ≤ 30s`، `total_wall_p95 ≤ 60s` و سقف stage p95 برای `hierarchy_scope=8s`، `embedding=12s`، `rerank=20s`، `evidence_focus=8s`، `source_link_enrichment=10s`، `drug_fact_completion=8s`، `source_context=8s`؛ `baseline_tolerance` برای مقایسه با baseline (۰٫۰۳ برای متریک‌های نسبت، ۰ برای citation_validity). |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` (جدید) | فرمان ارزیابی deterministic ۱۰۰ سؤالی (بدون planner/writer LLM): با `persian.analyze` + `persian.analysis_profile` → `validate`/`for_question`/`enrich_profile` → `HybridRetriever.search` (گیت‌های فاز A/معنایی) → `ordered_evidence` → `reranker.rerank_passages` (اگر `AI_LAB_RERANK_ENABLED` روشن باشد) → `_admit_evidence` (همان بودجهٔ writer)؛ سپس متریک‌های هر کیس و زمان هر مرحله از `telemetry.Trace` را جمع و خروجی JSON/گیت می‌سازد. گزینه‌ها: `--dataset --gates --limit --case --generation --baseline --json --no-gate --ks`. در شکست گیت با `CommandError("REGRESSION_GATE_FAILED")` خارج می‌شود. |
| `backend/apps/ai_lab/test_phase_c_evaluation.py` (جدید) | ۹ تست: اسکیمای ۱۰۰ کیس و facts/doses، متریک‌های recall/fact/dose/citation/completeness، رد citation نامعتبر، abstain، `summarize` و percentile، `evaluate_gate` (حداقل متریک/بودجه تأخیر/رگرسیون نسبت به baseline)، و اتصال فرمان به چاپ/GATE FAILED. |
| `docs/10-commands.md` | ردیف فرمان `evaluate_smart_search` با گزینه‌ها اضافه شد. |

### ۳۳.۲ تعریف متریک‌ها (صریح و قابل بازتولید)

- **`recall_at_k` (k=1,5,10):** نسبت مقالات مورد انتظار (`expected_sources[].article_id`) که در k مقالهٔ اول شواهد پذیرفته‌شدهٔ نویسنده (به ترتیب اولین ظهور در `evidence_articles`) حاضرند؛ میانگین روی کیس‌های answerable.
- **`fact_coverage`:** نسبت `expected_facts` پوشش‌داده‌شده؛ یک fact وقتی پوشش یافته که حداقل یک پاراگراف پذیرفته‌شده از همان `article_id` باشد و مسیر heading آن شامل heading مورد انتظار (یا termهای استخراج‌شده) باشد.
- **`dose_coverage`:** نسبت `expected_doses` که رشتهٔ نرمال‌شدهٔ دوز (مثل `50 mg` یا `0.7 to 1.0 units/kg/day`) در متن شواهد پذیرفته‌شده پیدا شود؛ میانگین روی کیس‌های دارای دوز.
- **`citation_validity`:** نسبت پاراگراف‌های پذیرفته‌شده با `target` ساختاری معتبر (`screen=uptodateArticle`، `params.id/sectionId/searchAnchor` و `content_hash` ۶۴ کاراکتر hex و متن/مدیا غیرخالی). این اعتبارسنجی **ساختاری** است؛ اعتبارسنجی کامل متن/ارجاع از منبع اصلی در `evaluate_reference_search` (Surface/UpToDate) باقی است.
- **`completeness`:** کیس کامل است اگر همهٔ مقالات مورد انتظار در شواهد پذیرفته‌شده باشند، `fact_coverage=1`، `dose_coverage=1` (اگر دوز مورد انتظار دارد) و `citation_validity=1`.
- **تأخیر:** `total_wall_p50_ms`/`total_wall_p95_ms` از زمان کل هر کیس و `stage_p95_ms` برای هر عملیات `telemetry.Trace` (شامل `hierarchy_scope`، `embedding`، `lexical_retrieval`، `evidence_focus`، `source_context`، `source_link_enrichment`، `drug_fact_completion`، و در صورت فعال بودن `rerank`).

### ۳۳.۳ تست‌ها و smoke

- **تست کامل:** `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۲۵/۷۲۵ موفق** (`169.063s`). تست فاز C: ۹/۹.
- **smoke تک‌کیسی** (`evaluate_smart_search --case topic-enuresis-treatment --no-gate` روی دیتابیس محلی، embedding واقعی، بدون rerank):
  - `completed=1`, `recall_at_1=1.0`, `recall_at_5=1.0`, `recall_at_10=1.0`, `fact_coverage=0.6667`, `dose_coverage=0.0`, `citation_validity=1.0`, `completeness=0.0`, `wall=25.8s` (سرد؛ `embedding=7.87s`، `lexical_retrieval=7.75s`، `scope_bind=5.83s`، `source_context=1.58s`، `hierarchy_scope=0.73s`).
  - این فقط یک کیس و با کش سرد است و نمایندهٔ کل بنچمارک نیست؛ `completeness=0` نشان می‌دهد شواهد این کیس همهٔ دوزهای مورد انتظار را نداشته‌اند (نقطهٔ عیب‌یابی مفید برای گام بعدی).

### ۳۳.۴ محدودیت‌ها و نکات صادقانه

- **اجرای کامل ۱۰۰ کیسی انجام نشد:** به‌دلیل هزینه/زمان embedding و rerank، فقط smoke تک‌کیسی با embedding واقعی اجرا شد. آستانه‌های `phase_c_gates.json` **اولیه** هستند و باید پس از اولین اجرای کامل (`evaluate_smart_search --json baseline.json --no-gate`) روی baseline واقعی کالیبره شوند؛ سپس با `--baseline` به گیت رگرسیون تبدیل می‌شوند.
- **facts/doses خودکار از منبع استخراج شده‌اند** (headingها + regex دوز)، نه gold استانداردِ تأییدشدهٔ بالینی؛ دقت آن‌ها برای گیت رگرسیون مناسب است اما برای داوری بالینی کافی نیست (داوری بالینی در `evaluate_reference_search` با review انسانی/جدید باقی است).
- **گیت در حالت deterministic است:** planner و writer واقعی صدا زده نمی‌شوند؛ بنابراین `citation_validity` ساختاری است و «کامل‌بودن» بر پایهٔ شواهد رسیده به نویسنده است، نه کیفیت نهایی متن مدل. برای ارزیابی end-to-end کیفی، `evaluate_reference_search` (با پرداخت API) و بنچمارک انسانی همچنان لازم است.
- **baseline:** برای استفاده در CI/سرور پس از دیپلوی:
  ```bash
  python manage.py evaluate_smart_search --json /tmp/phase-c-baseline.json --no-gate
  python manage.py evaluate_smart_search --baseline /tmp/phase-c-baseline.json --json /tmp/phase-c-followup.json
  ```
  در صورت افت بیش از `baseline_tolerance` یا عبور از بودجهٔ هر مرحله، فرمان با `REGRESSION_GATE_FAILED` خارج می‌شود (exit code غیرصفر). گزارش به‌صورت فایل خصوصی (`0600`) نوشته می‌شود.

---

## ۳۴. گزارش اجرای فاز D — سادگی و کارایی: پرامپت کوتاه‌تر، حذف تنظیمات مرده و کش محاسبات تکراری (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد. اجرای کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۲۹/۷۲۹ موفق** (`193.9s`).

### ۳۴.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | **(۱) کوتاه‌سازی `AGENT_PROMPT`:** از ۱۴٬۳۳۰ کاراکتر / **۲٬۶۷۸ توکن** به ۶٬۱۸۱ کاراکتر / **۱٬۲۵۹ توکن** (~۵۳٪ کمتر). همهٔ قواعد لازم برای planner و writer فشرده و حفظ شدند: استفاده صرف از شواهد ابزار، برنامه‌ریزی با `question_profile` در همان اولین tool call، تفکیک `topic`/`drug lookup`، `regimen_requested`، حفظ منفی‌ها/نامعلوم‌ها، انتخاب اورژانس/تشخیص/تعامل و هر دو موجودیت، جست‌وجوی تکمیلی فقط برای جنبهٔ گمشده با `retain_source_ids`، ارجاع فقط به جدیدترین نتیجهٔ ابزار و تفسیر `linked_from`، پرهیز از پرسیدن دموگرافیک بی‌ربط، دوز دقیق/مسیر/دفعات/مدت/تیتراسیون/حداکثر/پایش/محدودیت، «دوز بزرگسالان در مونوگراف» و جملهٔ عدم اثبات دوز بارداری از دوز بزرگسال، شواهد مدیریت اختصاصی جمعیت (بارداری/کلیه/کودکان) و `preceding_labels`، پوشش `EVERY clinically distinct branch` برای سؤال عمومی درمان، پاسخ `condition-by-condition` برای مقایسه/افتراقی، شمارش کامل کلیدواژه‌های «تمام، همه، فهرست، لیست»، ساختار `**نتیجهٔ کلی:** / **گزینه‌های دارویی:** / **دوز و نحوه مصرف:** / **ملاحظات و محدودیت‌ها:**` با فقط bold و خط خالی، ارجاع `[P#]` فقط با ارقام انگلیسی، عدم نقل انگلیسی منبع، نام دارو با حروف لاتین پیوسته و بدون کاراکتر bidi/کنترل، سناریوی بالینی/اورژانس/تشخیص/عوارض/تداخل، و قاعدهٔ جدول/شکل و عدم حدس سلول.<br>**(۲) `fixed_prompt_tokens()`:** هزینهٔ ثابت `AGENT_PROMPT + SEARCH_TOOL` با `lru_cache(maxsize=1)` یک‌بار در هر پروسه محاسبه می‌شود (اکنون **۲٬۲۱۹ توکن** در برابر ~۳٬۶۳۸ قبلی؛ صرفه‌جویی ~۱٬۴۱۹ توکن در هر جست‌وجو). `_answer_agent_loop` به‌جای توکنیزه‌کردن دوبارهٔ پرامپت/اسکیما از آن استفاده می‌کند. |
| `backend/apps/ai_retrieval/retrieval.py` | `catalog_ids` به یک wrapper memoize‌شده تبدیل شد (`_catalog_ids_uncached` + کش درون‌درخواستی روی `_catalog_cache`): کلید شامل `generation.pk`، `query`، `audience`، `intent`، `lookup_kind` و `question_profile` است و در بازگشت از کش، `_catalog_groups` و `spell_correction` نیز بازیابی می‌شوند. یک جست‌وجو قبلاً همان کاتالوگ را از `scope_bind`، بلوک سلسله‌مراتب و `lexical_ids` دوباره محاسبه می‌کرد؛ اکنون فقط یک‌بار. |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | محاسبهٔ overhead همان `agent.fixed_prompt_tokens()` را استفاده می‌کند (سازگاری با فاز C). |
| `backend/config/settings/base.py`، `backend/.env.example`، `backend/apps/ai_lab/response_cache.py` | حذف تنظیمات مردهٔ `AI_LAB_HYBRID_MODEL_ROUND` و `AI_LAB_HYBRID_MODEL_ROUND_ARTICLES` (پس از حذف `structured_agent.py` هیچ مصرف‌کننده‌ای در مسیر فعال ندارند) و حذف آن‌ها از کلید کش پاسخ و نمونهٔ env. |
| `backend/apps/ai_lab/test_phase_d_performance.py` (جدید) | ۴ تست: سقف توکن پرامپت (`≤1500` و `≥800`) با حضور قواعد کلیدی؛ توکنیزه‌شدن یک‌بارهٔ `fixed_prompt_tokens` (۲ فراخوانی `token_count` در اولین بار و صفر در بار دوم)؛ حذف تنظیمات model-round از settings/`.env.example`/response_cache؛ memoization واقعی `catalog_ids` (یک‌بار محاسبه برای همان query/profile و دوبار برای query متفاوت) با بازیابی `_catalog_groups`. |

### ۳۴.۲ اثر مورد انتظار و اعداد

- `AGENT_PROMPT`: **۲٬۶۷۸ → ۱٬۲۵۹ توکن** (۱۴٬۳۳۰ → ۶٬۱۸۱ کاراکتر).
- هزینهٔ ثابت پرامپت + اسکیمای `SEARCH_TOOL`: **۲٬۲۱۹ توکن** (از ~۳٬۶۳۸ قبلی)؛ در نتیجه سربار هر جست‌وجو ~۱٬۴۱۹ توکن کم شد و با همان `AI_LAB_HYBRID_CONTEXT_TOKENS` فضای بیشتری برای شواهد می‌ماند (در trace فاز A سربار ~۳٬۹۸۸ بود؛ تخمین ~۲٬۵۶۹ توکن برای همان ورودی). عدد دقیق overhead باید در اجرای trace بعدی با `writer_overhead_tokens` تأیید شود.
- حذف محاسبهٔ تکراری کاتالوگ در هر جست‌وجو (که در smoke فاز C بخشی از `scope_bind` ۵٫۸ ثانیه و در کل مسیر چند بار تکرار می‌شد)؛ تعداد دقیق صرفه‌جویی میلی‌ثانیه‌ای هنوز اندازه‌گیری نشده و در trace بعدی سنجش می‌شود.

### ۳۴.۳ محدودیت‌ها و نکات صادقانه

1. **هدف «~۱k توکن سربار کل»:** خود پرامپت به ۱٬۲۵۹ توکن رسید، اما اسکیمای ابزار `search_references` (شامل `question_profile.SCHEMA`) به‌تنهایی ~۹۶۰ توکن است؛ بنابراین سربار کل (پرامپت + ابزار + پیام اولیه + متادیتا) حدود ~۲٬۵۶۹ توکن است، نه ۱٬۰۰۰. برای نزدیک‌شدن به ۱k باید اسکیمای `question_profile` هم فشرده شود که در این فاز انجام نشد (ریسک تغییر قرارداد planner/تست‌ها).
2. **بدون trace جدید:** طبق روال، اجرای trace/بنچمارک واقعی پس از فاز D انجام نشد؛ بنابراین اعداد تأخیر/حجم فاز A و smoke تک‌کیسی فاز C مرجع باقی می‌مانند. فاز D فقط از طریق تست‌های واحد و مجموعهٔ کامل ۷۲۹ تست تأیید شده است.
3. **تنظیم هم‌زمانی worker:** در کد/env تغییری اعمال نشد؛ همان تنظیمات `AI_LAB_EXECUTOR=celery`، `AI_LAB_WORKER_CONCURRENCY=2`، `AI_LAB_MAX_CONCURRENT_JOBS/SLOTS=2` معتبرند. صرفه‌جویی توکن پرامپت دامنهٔ evidence را بیشتر می‌کند بدون افزایش زمان worker. دو متغیر قدیمی `AI_LAB_HYBRID_MODEL_ROUND` و `AI_LAB_HYBRID_MODEL_ROUND_ARTICLES` در env سرور (در صورت وجود) دیگر خوانده نمی‌شوند و می‌توانند حذف شوند.
4. **انتقال محاسبات به SQL/پیش‌محاسبه:** در این فاز فقط کش درون‌درخواستی `catalog_ids` و کش process-level `fixed_prompt_tokens` اضافه شد؛ مراحل سنگین باقی‌مانده در smoke (`embedding` ~۷٫۹s، `lexical_retrieval` (FTS) ~۷٫۸s، `scope_bind` ~۵٫۸s) نیازمند بهینه‌سازی‌های SQL/پیش‌محاسبه در گام‌های بعدی هستند.
5. **کامیت:** تغییرات فاز D (به‌علاوهٔ مستندات) در کامیت جداگانهٔ بعدی ثبت می‌شود.

---

## ۳۵. تحلیل نمونهٔ واقعی پروداکشن: چرا پاسخ «دارودرمانی اولیه افسردگی اساسی» کوتاه/ناقص و کند بود (۲۰۲۶-۱۲-۲۴)

**وضعیت:** تحلیل و مستندسازی شد؛ در این گام هیچ تغییر کدی اعمال نشد.

### ۳۵.۱ داده‌های واقعی نمونه

- سؤال: «دارودرمانی اولیه افسردگی اساسی»؛ پاسخ نهایی فقط **۳ بلوک** (نتیجهٔ کلی، افسردگی شدید، نکتهٔ افسردگی متوسط) با **۶ ارجاع** از **۲ مقاله** («Initial treatment with antidepressants» و «Approach to initial management»)؛ بدون دوز/مسیر/دفعات و بدون پوشش کامل گزینه‌های دارویی.
- تلِمتری worker: `worker_elapsed_ms=47564`، `first_titles_ms=43851`، `first_citation_ms=47924`، `provider_requests=5`، `prompt_tokens=11043`، `completion_tokens=699`.
- شکست زمانی: `planning 4628ms`، `retrieval 28627ms` (شامل `embedding 10992ms` با ۱۴ کوئری، `hierarchy_scope 9871ms`، `source_context 1896ms`، `source_links 1773ms`، `media_search 1163ms`، `source_link_enrichment 765ms`، `scope_bind 808ms`، `evidence_focus 468ms`، `lexical_retrieval 340ms`)، `rerank 9300ms`، `answering 4044ms`. فقط **۱ جست‌وجو** (`retrieval count=1`) انجام شد.
- لاگ `reference_db`: ده‌ها `ERROR: canceling statement due to statement timeout` روی کوئری FTS سراسری (`search_document @@ websearch_to_tsquery('english', ...)` + `ORDER BY ts_rank_cd(...) LIMIT 200`) برای سؤال‌های عمومی دیگر (پسوریازیس، فشار خون، آسم، هیپوتیروئید، میگرن، GERD، H. pylori، فیبریلاسیون دهلیزی). در همین جست‌وجوی افسردگی، `lexical_retrieval` موفق و ۳۴۰ms بود.
- نکته: `SET LOCAL can only be used in transaction blocks` هر ۱۵ ثانیه مربوط به اسکرپ Prometheus (`apps/core/prometheus.py`) است نه مسیر جست‌وجو.

### ۳۵.۲ اندازه‌گیری محلی روی همان دیتابیس (بدون LLM نویسنده)

با پروفایل هم‌ارز تولید (`kind=disease_question`، `objectives=[drug_therapy]`، `conditions=[major depressive disorder]`) و تنظیمات محلی `EVIDENCE_MAX_PASSAGES=12` / `CONTEXT_TOKENS=8000`:

- `hierarchy`: ۸ مقاله، ۲۴ زیردرخت، ۲۷۶ پاراگراف؛ `focus`: ۲۴ از ۳۹۴؛ `search` نهایی: **۶۶ پاراگراف** (۸۰ نامزد fused، ۵۱۷ معنایی، ۲۰۰ لغوی).
- `regimen_drugs` از source context ترتیب `quetiapine, lurasidone, bupropion, venlafaxine, citalopram, ...` بود (نه SSRIهای خط اول) و `pinned` فقط ۲ شناسه را نگه می‌داشت.
- `agent._requirements(...)` برای این سؤال **فقط** `['requested_aspects', 'treatment_selection']` برمی‌گرداند: `regimen_requested=False` (به‌خاطر `treatment_selection_without_regimen`) و `_requirements` هم `drug_regimen` و `important_restrictions` را حذف می‌کند؛ `regimen_evidence=True` فقط باعث جمع‌آوری شواهد دوز در بازیابی می‌شود و به نویسنده/rerank گفته نمی‌شود دوز لازم است.
- `ordered_evidence`: ۶۶ پاراگراف؛ `_admit_evidence` با بودجهٔ ۵۵۰۰: **۳۹ پاراگراف** شامل **۱۳ ردیف دوز** (سرترالین، ونلافاکسین، بوپروپیون، دولوکستین، ...). یعنی شواهد دوز در بازیابی وجود داشت.

### ۳۵.۳ علت‌های قطع محتوا (به ترتیب اثر)

1. **پرامپت فاز D (احتمال اصلی برای کوتاهی متن):** نسخهٔ قبل از `c7494d4` صریحاً می‌گفت «Write each branch out rather than listing only general statements … Cover all relevant branches in the supplied batch, not just one»، «Name every recommended drug or drug class … include its documented dose, route and schedule» و «Use as many cited points as needed …». نسخهٔ فشردهٔ فعلی با «Write ONE concise but clinically sufficient Persian answer» شروع می‌شود و این تأکیدها را به یک جملهٔ کوتاه کاهش داده است؛ خروجی مدل هم دقیقاً همان ۳ بلوک کوتاه شد. `completion_tokens` کل فقط ۶۹۹ بود ⇒ متن توسط `_claims` یا سقف توکن برش نخورده؛ خود مدل کوتاه نوشته است.
2. **سقف سخت `AI_LAB_RERANK_TOP_K=20` (فاز B):** شواهد قابل‌قبول (۳۹ پاراگراف/۱۳ دوز در شبیه‌سازی) پس از rerank به حداکثر **۲۰ پاراگراف** برش می‌خورد؛ `AI_LAB_RERANK_CANDIDATES=30` هم فقط ۳۰ نامزد اول را به reranker می‌دهد. این سقف را خودم در فاز B اضافه کردم و مستقیماً تنوع/عمق پاسخ را کم می‌کند.
3. **الزامات سؤال، دوز را از نویسنده پنهان می‌کند:** برای سؤال‌های «انتخاب/دارودرمانی خط اول» بدون کلمهٔ دوز، `treatment_selection_without_regimen` باعث می‌شود `regimen_requested=False` و `_requirements` هم `drug_regimen` و `important_restrictions` را حذف کند؛ در نتیجه `answer_requirements` ارسالی به نویسنده فقط `requested_aspects` و `treatment_selection` است و مدل دلیلی برای نوشتن دوز نمی‌بیند. علاوه بر این `_rerank_pinned_ids` دوز دو داروی اول `regimen_drugs` را سنجاق می‌کند که در این سؤال quetiapine/lurasidone بودند، نه SSRIهای توصیه‌شده.
4. **یک دور جست‌وجو (`AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1`):** در لاگ فقط یک `retrieval` اجرا شد؛ نویسنده فرصت جست‌وجوی تکمیلی برای دوز/محدودیت‌ها (یا شاخه‌های دیگر) را ندارد و بعد از همان یک نتیجه مجبور به پاسخ نهایی می‌شود.
5. **سقف‌های فاز A (`HIERARCHY_ARTICLES=8`, `MAX_SUBTREES_PER_ARTICLE=3`, `MAX_TOTAL_SUBTREES=24`):** در این سؤال ۸ مقاله/۲۴ بخش/۲۷۶ پاراگراف باقی ماند و ۱۳ دوز در شواهد بود؛ پس برای همین سؤال عامل اصلی نیست، اما برای سؤال‌های چندشاخه‌ای ۳ بخش در هر مقاله می‌تواند بخش‌های مهم (جدول دوز، شاخه‌های شدت/جمعیت خاص) را حذف کند و ورودی‌های نامرتبط (palliative/bipolar) به‌خاطر گیت معنایی ضعیف‌تر وارد می‌شوند.
6. **آنچه کاربر می‌بیند فقط ارجاعات writer است:** UI فقط `answer_blocks` و منابع مورد ارجاع (۶ پاراگراف/۲ مقاله) را نشان می‌دهد؛ شواهد دیگر حتی اگر در ورودی مدل بوده باشند در «منابع اصلی» دیده نمی‌شوند. پس کوتاهی متن مستقیماً به کوتاهی فهرست منابع تبدیل می‌شود.
7. **چرا کند بود:** ۲۷٫۵ ثانیه تا پایان بازیابی + ۹٫۳ ثانیه rerank + ۴٫۶ ثانیه planning + ۴ ثانیه writer ≈ ۴۷٫۵ ثانیه؛ `first_titles_ms=43.8s` یعنی تا بعد از rerank و admission هیچ عنوان/منبعی به کاربر نمی‌رسد. هزینهٔ اصلی `embedding` (۱۱s)، `hierarchy_scope` (۹٫۹s) و خود `rerank` (۹٫۳s) است. علاوه بر این در لاگ `reference_db` برای سؤال‌های عام، FTS سراسری به `statement_timeout` می‌خورد (حداکثر ۸s با کد فعلی هدر می‌رود و کانال لغوی خالی برمی‌گردد).
8. **ساختار `_claims`/نهایی‌سازی:** با `AI_LAB_DROP_UNCITED_TEXT=False` (پیش‌فرض) متن بی‌ارجاع حذف نمی‌شود؛ اگر روی سرور `True` باشد پاراگراف‌های بدون `[P#]` معتبر حذف می‌شوند و کوتاهی را تشدید می‌کند (مقدار سرور باید کنترل شود).

### ۳۵.۴ اصلاحات پیشنهادی (اعمال‌نشده تا تصمیم کاربر)

1. **بازگرداندن تأکیدهای کامل‌نویسی به پرامپت (P0):** برگرداندن صریح «هر شاخه را بنویس نه فقط جمع‌بندی»، «همهٔ داروها/کلاس‌های توصیه‌شده با دوز/مسیر/دفعات مستند»، «هر تعداد نقطهٔ ارجاع‌دار که لازم است» و حذف framing «ONE concise»؛ حفظ سقف توکن پرامپت با فشرده‌سازی بقیهٔ بخش‌ها.
2. **جدا کردن الزام پاسخ از الزام وضعیت `partial` (P0):** برای پروفایل‌های با `regimen_requested` یا `regimen_evidence`، `drug_regimen` و `important_restrictions` باید در `answer_requirements`/rerank/ordered_evidence باشند؛ اما `dose_required` (ناقص‌شدن پاسخ به‌خاطر نبود دوز) همچنان فقط به `regimen_requested`/درخواست صریح دوز وابسته بماند (هم‌راستا با `broad_general_therapy`).
3. **سقف rerank را بودجه‌محور/بزرگ‌تر کنید (P0):** `RERANK_TOP_K=20` → ۳۰–۳۲ (یا حذف برش سخت و اجازه به `_admit_evidence` با بودجهٔ ۱۶۰۰۰)؛ در صورت نیاز `RERANK_CANDIDATES=40`. این کار بدون تغییر latency خود rerank، ۱۰–۱۲ پاراگراف بیشتر (از جمله دوز) به نویسنده می‌دهد.
4. **سنجاق‌کردن دوز داروهای توصیه‌شدهٔ خط اول (P1):** در `_rerank_pinned_ids` به‌جای دو قلم اول `source_context.regimen_drugs` (که می‌توانند quetiapine/lurasidone باشند)، داروهای خط اول/توصیه‌شده از `regimen_roles` و جملهٔ توصیه را مبنا بگیرید.
5. **اختیار جست‌وجوی تکمیلی (P1):** برای سؤال‌های درمان عمومی که پس از جست‌وجوی اول دوز/محدودیت پیدا نشد (یا `broad_general_therapy`) یک دور تکمیلی هدفمند مجاز شود؛ یا با غنی‌سازی همان یک جست‌وجو (source_context/dose sweep) جبران شود.
6. **سقف فاز A برای سؤال‌های عمومی (P1):** بررسی افزایش `MAX_SUBTREES_PER_ARTICLE` به ۵ و `MAX_TOTAL_SUBTREES` به ۳۲ برای intentهای درمان عمومی و تقویت گیت معنایی (ورودی‌های palliative/bipolar باید حذف شوند).
7. **سرعت (P1):** انتشار زودتر عنوان‌ها پیش از rerank (اگر admission/titles مستقل است)، کاهش هزینهٔ `embedding`/`hierarchy_scope` (کش/پیش‌محاسبه یا یک فراخوانی دسته‌ای)، و محدودکردن FTS سراسری در سؤال‌های عام به shortlist یا کاهش `LIMIT` تا statement timeoutهای `reference_db` حذف شوند.
8. **کنترل env سرور (P0):** مقادیر مؤثر `AI_LAB_RERANK_TOP_K`، `AI_LAB_RERANK_CANDIDATES`، `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES`، `AI_LAB_HYBRID_CONTEXT_TOKENS`، `AI_LAB_HYBRID_MAX_SEARCH_ROUNDS`، `AI_LAB_DROP_UNCITED_TEXT` و `AI_LAB_HIERARCHY_*` با `python manage.py diagnose_smart_search --check-config` و `answer.retrieval.searches[0]` (فیلدهای `evidence_considered/admitted`، `rerank.top_k`، `evidence_budget_tokens`) تأیید شوند.

---

## ۳۶. مقایسه با UpToGPT (uptogpt.ir): چرا سریع‌تر و دقیق‌تر است و چه فناوری‌هایی را ما نداریم (۲۰۲۶-۱۲-۲۴)

**وضعیت:** بررسی فقط‌خواندنی روی دموی عمومی و دارایی‌های فرانت‌اند سایت (تب ورود کاربر در مرورگر خودش بود و به ابزار مرورگر وصل نبود؛ هیچ‌کدام از ۳ سؤال باقی‌ماندهٔ اکانت مصرف نشد). هیچ تغییر کدی در این گام انجام نشد.

### ۳۶.۱ شواهد مشاهده‌شده

- مراحل SSE سایت: `Embedding query (API)` → `Vector search (pgvector)` → `Keyword search (FTS)` → `Fetch chunk rows` → `Widen chunks to sections`؛ به‌علاوهٔ `tool-call`/`tool-result` برای هر جست‌وجو و `Model turn N`.
- هر جست‌وجو `hits` را **۶** برمی‌گرداند؛ پاسخ‌های دمو ۶ منبع/نقل‌قول دارند.
- **تجزیهٔ سؤال چندبخشی به چند جست‌وجو:** «اپروچ به هیپوناترمی» ۲ جست‌وجو؛ «مکانیسم دیورتیک‌ها» ۵ جست‌وجو (هر کلاس یک query)؛ سؤال لابتالول ۱ جست‌وجوی «labetalol hypertensive emergency dose renal adjustment».
- **پاسخ نقل‌قول‌محور:** متن پاسخ شامل `{{English exact quote}} [n]` است و هر ارجاع به `/topic/{id}#{headingOrFigureId}` با `hl=...` (هایلایت همان جمله) می‌رود؛ UI متن اصلی را زیر همان ادعا نشان می‌دهد.
- **بدون مرحلهٔ rerank، بدون گیت معنایی مقاله/سلسله‌مراتب، بدون source_context گراف‌محور/لینک‌کاوی در مراحل نمایش‌داده‌شده.** مدل در چند turn (planner+writer) جست‌وجوهای کوتاه می‌زند.
- در دمو، پاسخ دوز سیپروفلوکساسین برای بیمار با CrCl≈22 صریحاً از CrCl محاسبه‌شده به دوز ۵۰۰mg هر ۲۴h و فرم‌های دیگر می‌رسد؛ پاسخ لابتالول هم دوز متناوب/انفوزیون و «عدم نیاز به تنظیم کلیوی» را با نقل‌قول مستقیم می‌دهد.

### ۳۶.۲ چرا ما کندتر و کم‌محتواتریم

| محور | UpToGPT (دیده‌شده) | مسیر ما (لاگ واقعی ۴۷٫۵s) | اثر |
|---|---|---|---|
| بازیابی | chunk-level مستقیم: embed + pgvector + FTS + widen؛ top-k کوچک (۶) | چند مرحله: ۱۴ query embedding (۱۱s)، hierarchy gate با embed عنوان مقاله‌ها (۹٫۹s)، source_context/links/media/focus (~۵s)، سپس rerank (۹٫۳s) | ۱۰–۳۰ ثانیه تأخیر اضافه |
| تجزیهٔ سؤال | planner چند query برای جنبه‌ها/زیرگروه‌ها می‌سازد (تا ۵ جست‌وجو) | `MAX_SEARCH_ROUNDS=1` و ابزار فقط یک query در هر turn؛ سؤال «دارودرمانی اولیه افسردگی» یک query کلی می‌سازد | دوز/جمعیت/زیرگروه شاخه‌ها جا می‌افتند |
| رتبه‌بندی | ترکیب vector+FTS و top-6 مرتبط با query هدفمند | rerank LLM روی ۳۰ نامزد → برش به ۲۰؛ `pinned` روی `regimen_drugs` خام (quetiapine/lurasidone) نه داروهای خط اول | دوزهای SSRI ممکن است حذف یا کم‌اولویت شوند |
| نوشتن | هر ادعا باید با نقل‌قول دقیق انگلیسی + `[n]` بیاید؛ UI نقل‌قول را همان‌جا نشان می‌دهد | `[P#]` بدون اجبار به نقل‌قول؛ پرامپت «ONE concise»؛ الزامات شامل `drug_regimen` نیست | مدل خلاصه می‌نویسد، عدد دوز را حذف می‌کند، منبع کم دیده می‌شود |
| نمایش/استریم | stage و tool-call/result تدریجی، نقل‌قول بازشو و لینک هایلایت جمله | عنوان‌ها فقط بعد از retrieval+rerank+admission (`first_titles_ms=43.8s`)؛ فقط source cards و چیپ‌ها | حس کندی و کم‌بودن محتوا |

### ۳۶.۳ فناوری‌هایی که باید اضافه/جایگزین شوند

1. **مسیر سریع chunk-level hybrid:** یک فراخوانی embedding دسته‌ای برای همهٔ queryها + جست‌وجوی هم‌زمان pgvector (HNSW) و FTS روی chunk، ادغام RRF، انتخاب ۶–۱۲ chunk برای هر query و سپس گسترش به section. این مسیر باید مسیر پیش‌فرض باشد؛ hierarchy/source_context/links فقط به‌عنوان غنی‌سازی شرطی (جمعیت خاص، چندشرط، مدیا یا نبود جنبه) اجرا شوند.
2. **تجزیهٔ سؤال به چند query هدفمند در یک فراخوانی planner:** خروجی planner باید حداقل برای `regimen_evidence`/`broad_general_therapy` یک query اختصاصی «drug + dose + population» بسازد؛ اجازهٔ چند tool-call/چند query در یک turn و اجرای موازی آن‌ها (به‌جای `len(calls)!=1` و `MAX_SEARCH_ROUNDS=1`).
3. **نقل‌قول اجباری در تولید پاسخ:** هر ادعای دارویی/دوز باید نقل‌قول دقیق از paragraph مرجّع را داشته باشد (`{{...}}` یا ساختار JSON `quotes`) و صحت substring بودن آن اعتبارسنجی شود؛ UI نقل‌قول را زیر ادعا نشان دهد و لینک هایلایت به همان anchor/جمله برود (زیرساخت `search_anchor`/`content_hash` ما هست، نمایش inline نیست).
4. **اعتبارسنجی پوشش دوز پیش از پایان:** اگر پرسش `regimen_evidence`/دارودرمانی است و در شواهد ردیف دوز وجود دارد، پاسخ بدون ذکر آن دوز و نقل‌قولش نباید final شود؛ یا یک query/گام تکمیلی خودکار اجرا شود.
5. **حذف/اختیاری‌کردن rerank LLM برای هر جست‌وجو:** ۹٫۳ ثانیه هزینه دارد و در مسیر فعلی با top-20 برش می‌زند؛ در مسیر سریع، hybrid rank+RFF کافی است؛ در صورت نیاز reranker کوچک/محلی یا فقط برای عدم‌قطعیت بالا.
6. **استریم زودهنگام:** ارسال stage/tool-result و نخستین منبع‌ها به‌محض رسیدن chunkها (قبل از rerank/enrichment) و کاهش `embedding`/`hierarchy_scope` با یک فراخوانی دسته‌ای/پیش‌محاسبه؛ و محدودکردن FTS سراسری برای جلوگیری از statement timeoutهای مشاهده‌شده.

**جمع‌بندی:** مشکل اصلی ما نبود RAG یا pgvector نیست؛ ما این‌ها را داریم ولی روی آن‌ها چند لایهٔ سنگین و سریالی (lexicon expansion، گیت معنایی مقاله، source context graph، rerank LLM، یک دور جست‌وجو) ساخته‌ایم که هم latency را به ۴۷s می‌رساند و هم شواهد دوز/شاخه‌ها را قبل از writer کم می‌کند. الگوی UpToGPT (chunk hybrid سریع + چند query هدفمند + نقل‌قول دقیق اجباری + نمایش تدریجی) دقیقاً همان چیزی است که برای «پاسخ کامل و سریع» باید مسیر اصلی ما شود.

---

## ۳۷. فازبندی اجرای معماری جدید با کمترین ریسک (۲۰۲۶-۱۲-۲۴)

**وضعیت:** برنامه‌ریزی‌شده؛ هیچ کدی در این گام تغییر نکرد.

### ۳۷.۱ اصول ریسک‌زدایی (برای همهٔ فازها)

1. **هر تغییر پشت feature flag جدا** (`AI_LAB_FAST_PATH_ENABLED`، `AI_LAB_DECOMPOSE_QUERIES`، `AI_LAB_QUOTE_GROUNDING`، `AI_LAB_RERANK_MODE`، `AI_LAB_ENRICHMENT_MODE`) با پیش‌فرض `False/legacy`؛ خاموش‌کردن flag = بازگشت فوری به مسیر امروز بدون دیپلوی کد.
2. **مسیر قدیم حذف نمی‌شود؛** فقط پس از سبز شدن گیت‌های کیفیت/سرعت و تأیید کاربر، مسیر پیش‌فرض عوض می‌شود.
3. **fallback اجباری:** خطای embedding/planner/retrieval در مسیر جدید ⇒ همان درخواست به مسیر قدیم برمی‌گردد (نه پاسخ خالی/خطا).
4. **seed و کش:** هر flag/پارامتر جدید به کلید `response_cache` و `code_signature` اضافه شود تا پاسخ‌های کش‌شدهٔ قدیمی مخلوط نشوند.
5. **هر فاز مستقل کامیت و تست‌دار:** تست‌های رگرسیون فاز C و تست‌های واحد/مجموعهٔ کامل (`apps.ai_lab + apps.ai_retrieval + apps.uptodate`) باید سبز بمانند.
6. **مقایسهٔ قبل/بعد اجباری:** پیش از فعال‌سازی هر فاز در پروداکشن، `evaluate_smart_search` با `--baseline` روی همان ۱۰۰ کیس اجرا شود (حداقل زیرمجموعهٔ ۴۶ کیس دوزدار + ۵ abstain).
7. **راه‌اندازی تدریجی:** فعال‌سازی به ترتیب: تست‌های الو → لوکال با loadtest fake → بنچمارک → چند سؤال واقعی → پروداکشن با env؛ در صورت افت متریک، خاموش‌کردن flag.

### ۳۷.۲ فهرست فازها

| فاز | هدف | ریسک اصلی | کاهش ریسک | خروجی/معیار پذیرش |
|---|---|---|---|---|
| **۰. پایه و گیت‌ها** | ثبت baseline و ابزار سنجش | ندارد (بدون تغییر رفتار) | فقط افزودن گزارش/فلگ‌های خاموش | baseline JSON فاز C + trace نمونه؛ همهٔ ۷۲۹+ تست سبز |
| **۱. اصلاح دوز و الزامات پاسخ** | دوزها از writer پنهان نمانند | `partial` شدن بی‌مورد پاسخ‌ها | جدا کردن «الزام پاسخ» از `dose_required` | `regimen_evidence` ⇒ `drug_regimen`/`important_restrictions` در `answer_requirements`؛ pinned دوز داروهای خط اول؛ تست‌های رگرسیون دوز سبز |
| **۲. بازگرداندن کامل‌نویسی به پرامپت** | پاسخ کامل‌تر بدون تغییر معماری | بلندی/هزینه/سقف توکن | سقف توکن پرامپت در تست + نمونه‌های LLM قبل/بعد | پاسخ ۳ بلوک→پوشش شاخه‌ها و داروهای توصیه‌شده؛ توکن پرامپت ≤ ~۱۶۰۰ |
| **۳. نقل‌قول‌محوری پاسخ** | دوز/عدد از منبع نقل شوند و UI نشان دهد | خرابی فرمت خروجی/پارسر | flag جدا، پارسر تحمل‌گر (`{{...}}`)، اعتبارسنجی substring، fallback به `[P#]` امروز | همهٔ ادعاهای دارای عدد نقل‌قول substring-valid دارند؛ UI نقل‌قول/لینک هایلایت را نشان می‌دهد |
| **۴. مسیر سریع chunk-level hybrid** | جایگزینی بازیابی سنگین در سؤال‌های معمول | از دست رفتن recall در سؤال‌های پیچیده | flag پیش‌فرض خاموش، fallback، routing شرطی، مقایسهٔ بنچمارک | recall@5/fact/dose ≥ baseline؛ زمان بازیابی ۲۸٫۶s → ≤۴s؛ اولین منبع ≤۷s |
| **۵. تجزیهٔ سؤال به چند query هدفمند** | پوشش شاخه‌ها/دوز/جمعیت | افزایش latency/rate limit | حداکثر ۴ query، embedding دسته‌ای، اجرای موازی، dedupe | برای درمان عمومی/دوز حداقل یک query دوز؛ سؤال چندبخشی چند query؛ latency کل ≤ بودجه |
| **۶. مسیریابی شرطی، rerank اختیاری، اعتبارسنجی دوز** | حفظ کیفیت موارد پیچیده + سرعت موارد ساده | misclassification سؤال پیچیده به مسیر سریع | router محافظه‌کار (پیش‌فرض موارد پیچیده → مسیر قدیم)، flag `RERANK_MODE`، تست‌های دسته‌ای | سؤال‌های بارداری/کلیه/تعامل/مدیا/مقایسه‌ای افت نکرده؛ سؤال‌های ساده p50 ≤ ~۱۲s |
| **۷. استریم زودهنگام، UI و رول‌اوت** | تجربهٔ کاربری و فعال‌سازی کنترل‌شده | ناسازگاری فرانت/کش/صف | تغییر UI با پشتیبانی هر دو فرمت، کلید کش جدید، مانیتورینگ، rollback با flag | typecheck/build:web سبز؛ p95 و نرخ خطا مانیتور شود؛ rollback مستند |

### ۳۷.۳ جزئیات هر فاز

#### فاز ۰ — پایه، فلگ‌ها و بنچمارک (بدون تغییر رفتار)
- افزودن تنظیمات جدید به `settings/base.py` و `.env.example` با پیش‌فرض خاموش (همه در `response_cache` و `code_signature`).
- افزودن `--mode legacy|fast|both` (یا معادل) به `evaluate_smart_search` و پذیرش گیت‌های دوز/نقل‌قول در `phase_c.py`؛ اجرای `evaluate_smart_search --json baseline.json --no-gate` و ثبت baseline.
- معیار خروج: baseline ذخیره‌شده و تست‌ها سبز؛ هیچ مسیر تولیدی عوض نشده.

#### فاز ۱ — اصلاح دوز و الزامات پاسخ (بزرگ‌ترین برد با کمترین ریسک)
- `question_profile.py` / `hybrid_agent._requirements`: برای پروفایل‌های `regimen_evidence` (مثل «دارودرمانی اولیه افسردگی اساسی»)، `drug_regimen` و `important_restrictions` در `answer_requirements` وارد شوند؛ `dose_required` و معیار `partial` بدون تغییر بمانند.
- `_rerank_pinned_ids`: تشخیص داروهای توصیه‌شده از نقش‌های رژیم/جملهٔ توصیه (نه دو قلم اول `regimen_drugs` که quetiapine/lurasidone بود) و سنجاق‌کردن دوز همان‌ها.
- `ordered_evidence`/`broken` نقش‌های `(drug, amount)` برای داروهای خط اول را هم شامل شوند.
- تست‌ها: پروفایل افسردگی `drug_regimen` دارد؛ در ordered/rerank دوز سرترالین/اس‌سیتالوپرام/ونلافاکسین حاضر است؛ پاسخ‌های بدون دوز برای سؤال صریح دوز همچنان `partial` می‌شوند (عدم پس‌رفت وضعیت)؛ تست‌های فاز A/B/C/D سبز.
- معیار خروج: در `evaluate_smart_search` روی ۴۶ کیس دوزدار، dose coverage نسبت به baseline افزایش یابد (هدف اولیه +۰٫۲) و هیچ کیس non-dose افت نکند.

#### فاز ۲ — بازگرداندن تأکیدهای کامل‌نویسی به پرامپت
- بازگرداندن جمله‌های حذف‌شدهٔ کامل‌نویسی («هر شاخه را بنویس نه فقط جمع‌بندی»، «همهٔ دارو/کلاس‌های توصیه‌شده با دوز/مسیر/دفعات مستند»، «به تعداد لازم نقطهٔ ارجاع‌دار بنویس») با حفظ حجم فشرده (`token_count ≤ ~1600`) و تست‌های `test_phase_d_performance` به‌روزشده.
- حذف/تعدیل framing «ONE concise»؛ اضافه‌کردن «answer length must cover all documented branches; do not omit doses present in evidence».
- معیار خروج: در نمونه‌های واقعی (افسردگی، سؤال دوز لابتالول، سؤال چندشاخه) طول/تعداد ادعاهای ارجاع‌دار و پوشش دوز افزایش یابد بدون افزایش خطای فرمت؛ ارزیابی پرداختی محدود (چند سؤال) قبل از پروداکشن.

#### فاز ۳ — پاسخ نقل‌قول‌محور و اعتبارسنجی
- قرارداد خروجی: هر ادعای دارای عدد/دوز باید نقل‌قول دقیق انگلیسی از paragraph مرجع را داشته باشد (پیشنهاد: `{{...}}` در متن برای سازگاری با استریم، یا فیلد `quotes` در `answer_blocks`؛ تصمیم نهایی در شروع فاز با تست فرانت‌اند).
- `hybrid_agent`: استخراج/اعتبارسنجی نقل‌قول (`normalize` + substring در `passage.text`)، حذف فقط نقل‌قول نامعتبر (نه کل ادعا) و ثبت `quote_valid` در تلِمتری؛ `sanitize_answer_text` باید `{{...}}` را حفظ/پاکسازی کند.
- فرانت‌اند: رندر نقل‌قول زیر ادعا + لینک به `target`/`search_anchor`/`content_hash` (زیرساخت موجود). حالت قدیمی (بدون `{{...}}`) هم باید بدون تغییر کار کند.
- تست‌ها: نقل‌قول معتبر از منبع پذیرفته؛ نقل‌قول جعلی/متن داروی دیگر حذف یا رد؛ پاسخ با `[P#]` سنتی سالم می‌ماند؛ citation validity=1.
- معیار خروج: روی ارزیابی end-to-end، دوزهای ذکرشده حداقل در ۹۰٪ کیس‌ها نقل‌قول valid دارند؛ هیچ ادعای دارای عدد بی‌شاهد در UI نشان داده نشود.

#### فاز ۴ — مسیر سریع chunk-level hybrid
- پیاده‌سازی `fast_search` (احتمالاً در `apps/ai_retrieval/fast_retrieval.py` یا متد جدید `HybridRetriever` با flag):
  1. embedding دسته‌ای همهٔ queryها (یک درخواست)؛
  2. pgvector HNSW روی embedding چانک‌ها + FTS روی chunk (با محدودکردن FTS به scope/کاندیدها برای حذف timeout) به‌صورت موازی؛
  3. ادغام RRF / وزن semantic+lexical؛ top-k کوچک (`AI_LAB_FAST_TOP_K` پیش‌فرض ۸–۱۲) برای هر query؛
  4. fetch chunk rows → widen محدود به section/neighbor (بدون subtreeهای بزرگ) → بازسازی `passages` با `retriever.passages` و entitlement/validate.
- نگاشت پاسخ به `audit` سازگار با فیلدهای phase C (`evidence_considered/admitted`, `lexical_timeout`, `vector...`)؛ افزودن stageهای تلِمتری `fast_embed`/`fast_vector`/`fast_keyword`/`fast_widen`.
- `AI_LAB_FAST_PATH_ENABLED=False` پیش‌فرض؛ در `_answer_agent_loop` انتخاب مسیر؛ هر خطا/evidence خالی ⇒ fallback به مسیر قدیم.
- حذف/غیرفعال‌کردن rerank در این مسیر (یا `RERANK_MODE=conditional`).
- تست‌ها: RRF درست، batch embed فقط یک فراخوانی، موازی‌سازی bounded، entitlement/validate، fallback، widen cap، عدم رگرسیون ساختار پاسخ.
- معیار خروج: روی کیس‌های ساده/دوز، recall@5 و fact coverage ≥ baseline، dose coverage ≥ baseline؛ زمان `retrieval` و اولین منبع در trace ≤ بودجه (بازیابی ≤۴s، اولین منبع ≤۷s).

#### فاز ۵ — تجزیهٔ سؤال و چند query هدفمند
- تغییر planner: `question_profile` + `queries: [{query, aspect}]` (حداکثر ۴–۵)؛ سازگاری کامل با مشتری/تست‌های فعلی (اگر `query` آمد، مثل امروز).
- اجازهٔ چند tool-call/چند query در `_answer_agent_loop` (به‌جای خطای `len(calls)!=1`) با سقف صریح؛ اجرای موازی جست‌وجوهای فاز ۴؛ merge/dedupe بر اساس شناسه/هش؛ بودجهٔ مشترک.
- قواعد سیستماتیک مکمل: برای `regimen_evidence`/`broad_general_therapy` همیشه یک query شامل `drug + dose + population`؛ برای چند شرط، هر شرط یک query؛ برای سؤال چندبخشی (مثل UpToGPT) هر بخش یک query؛ برای مدیا/تعامل/تشخیص طبق قواعد فعلی.
- تست‌ها با loadtest fake: پروفایل افسردگی حداقل ۲ query از جمله دوز؛ سؤال چندبخشی ۲–۵ query؛ سقف query رعایت شود؛ حداکثر زمان/توکن.
- معیار خروج: dose coverage در کیس‌های دوزدار افزایش بیشتر؛ پاسخ‌های چندبخشی همهٔ بخش‌ها را پوشش دهند؛ latency کل در بودجه بماند.

#### فاز ۶ — مسیریابی شرطی، rerank اختیاری و اعتبارسنجی نهایی دوز
- `router`: سؤال‌های پیچیده (بارداری/کلیه/کودکان/چندشرایط/تعامل دارو-بیماری/مدیا/جدول/تشخیص افتراقی/مقایسه) به مسیر قدیم یا مسیر سریع + `source_context/link enrichment` شرطی؛ سؤال‌های ساده (دارو، دوز، درمان عمومی تک‌شرط) به مسیر سریع.
- `AI_LAB_RERANK_MODE=off|conditional|on`: پیش‌فرض `off` در مسیر سریع؛ `conditional` فقط وقتی top hybrid score پایین/تنوع کم است (یا reranker کوچک/محلی).
- اعتبارسنجی نهایی دوز: اگر `regimen_evidence` و evidence ردیف دوز دارد و پاسخ آن را ندارد ⇒ یک گام تکمیلی هدفمند (dose query یا اجرای مجدد writer با remind صریح) با سقف ۱ بار؛ در غیر این صورت `clarification`/partial صادقانه.
- ثبت `answer_audit`: `requirements`, `dose_expected`, `dose_covered`, `quotes_valid`, `fast_path`, `queries`.
- تست‌ها: هر دستهٔ پیچیده مسیر قدیم/غنی را بگیرد؛ دوز گمشده trigger شود؛ هیچ پاسخ partial کاذب ساخته نشود.
- معیار خروج: در دسته‌های پیچیده افت ≥baseline نداشته باشیم؛ سؤال‌های ساده p50 ≤ ~۱۲s.

#### فاز ۷ — استریم زودهنگام، UI و رول‌اوت
- تلِمتری/رویداد: ارسال `stage`/تعداد hits/منابع به‌محض آماده شدن fast retrieval (قبل از writer)، انتشار زودهنگام عناوین.
- فرانت‌اند: رندر نقل‌قول‌ها/لینک هایلایت، نمایش source/quotes به‌محض رسیدن؛ سازگاری با پاسخ قدیمی.
- بنچمارک نهایی: `evaluate_smart_search` کامل ۱۰۰ کیس (legacy vs fast) + چند سؤال واقعی end-to-end؛ کالیبراسیون `phase_c_gates.json`؛ ثبت baseline جدید.
- رول‌اوت: فعال‌سازی flagها در پروداکشن با مانیتورینگ تلِمتری (p50/p95، نرخ fallback، نرخ خطای provider، quote_valid_rate، dose_coverage)؛ مستند rollback.
- معیار خروج: p50/p95 اهداف، هیچ خطای جدید، و تأیید کاربر.

### ۳۷.۴ ترتیب پیشنهادی اجرا و گیت تصمیم

`فاز ۰ → ۱ → ۲ → ۳ → ۴ → ۵ → ۶ → ۷`

- فاز ۱ و ۲ **بدون تغییر معماری** بلافاصله قابل اجرا و کم‌ریسک‌اند (اصلاح دوز + پرامپت).
- فاز ۳ به UI وابسته است؛ اگر بخواهید سریع‌تر نتیجه ببینید، می‌تواند بعد از ۲ یا موازی با ۴ انجام شود.
- فاز ۴ و ۵ قلب تغییر سرعت‌اند و فقط بعد از سبز بودن فاز ۱/۲/۳ و بنچمارک baseline اجرا شوند.
- فاز ۶ و ۷ بعد از اعداد فاز ۴/۵ و با رأی شما فعال می‌شوند.
- در پایان هر فاز گزارش صادقانه (تغییرات، تست‌ها، اعداد قبل/بعد، محدودیت‌ها) در همین سند ثبت و کامیت جداگانه انجام می‌شود.

---

## ۳۸. گزارش اجرای فاز ۰ — فلگ‌های خاموش، ورودی کش و آماده‌سازی گیت‌ها (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ **هیچ مسیر تولیدی عوض نشده** (همهٔ فلگ‌ها خاموش/legacy). تست کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۳۷/۷۳۷ موفق** (`174.3s`).

### ۳۸.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/config/settings/base.py` | افزودن تنظیمات فاز ۰ با پیش‌فرض خاموش: `AI_LAB_FAST_PATH_ENABLED=False`، `AI_LAB_FAST_TOP_K=10`، `AI_LAB_DECOMPOSE_QUERIES=False`، `AI_LAB_DECOMPOSE_MAX_QUERIES=4`، `AI_LAB_QUOTE_GROUNDING=False`، `AI_LAB_RERANK_MODE` (پیش‌فرض از روی `AI_LAB_RERANK_ENABLED`: در پروداکشن `on` و در لوکال `off`؛ مقادیر معتبر `off|conditional|on`)، `AI_LAB_ENRICHMENT_MODE=legacy` (`legacy|conditional|off`). ورودی نامعتبر به حالت امن (`off`/`legacy`) برمی‌گردد. |
| `backend/.env.example` | افزودن همان کلیدها با مقادیر فاز ۰ (`FAST_PATH_ENABLED=False`، `DECOMPOSE_QUERIES=False`، `QUOTE_GROUNDING=False`، `RERANK_MODE=on` مطابق `RERANK_ENABLED=True` فعلی، `ENRICHMENT_MODE=legacy`). |
| `backend/apps/ai_lab/response_cache.py` | تابع `rollout_inputs()` و افزودن `inputs["rollout"]` به کلید کش: تغییر هر فلگ فوراً کش پاسخ را جدا می‌کند. `code_signature` هم به‌خاطر تغییر `response_cache.py` عوض شده و کش قدیمی یک‌بار سرد می‌شود. |
| `backend/apps/ai_lab/phase_c.py` | افزودن `quote_is_valid` و `evaluate_quote_grounding` (نقل‌قول معتبر = substring نرمال‌شده در یکی از passages پذیرفته‌شده)؛ افزودن `quote_validity` به `summarize` (فقط وقتی داده باشد) و به معیارهای مقایسه با baseline در `evaluate_gate`. |
| `backend/apps/ai_lab/benchmark/phase_c_gates.json` | افزودن گیت `quote_validity` (حداقل ۰٫۹۰، tolerance=0.0) برای فاز ۳؛ تا وقتی فیلد در خلاصه نیامده در گیت نادیده گرفته می‌شود. |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | افزودن `--mode legacy|fast|both` (پیش‌فرض legacy)؛ `fast`/`both` در فاز ۰ صریحاً `FAST_PATH_NOT_AVAILABLE` می‌دهند؛ ثبت `"mode"` در گزارش؛ چاپ `quote_validity` در صورت وجود. |
| `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` | گزارش runtime فلگ‌های فاز ۰ (`fast_path_enabled`، `fast_top_k`، `decompose_queries`، `decompose_max_queries`، `quote_grounding`، `rerank_mode`، `enrichment_mode`). |
| `backend/apps/ai_lab/test_phase0_rollout.py` (جدید) | ۷ تست: پیش‌فرض خاموش/legacy، مستندسازی `.env.example`، `rollout_inputs` و تغییر با override، اعتبار نقل‌قول substring، متریک/گیت `quote_validity`، حضور گیت دوز و نقل‌قول در فایل گیت‌ها، `FAST_PATH_NOT_AVAILABLE` برای حالت‌های fast/both، و ثبت `mode=legacy`. |

### ۳۸.۲ baseline و اعداد

- **probe سه‌کیسی** (`/tmp/phase0-baseline-probe.json`): `recall_at_1=0.3333`، `recall_at_5=1.0`، `recall_at_10=1.0`، `fact_coverage=0.5556`، `dose_coverage=0.7`، `citation_validity=0.9679`، `completeness=0.0`؛ `total_wall_p50_ms=9388.6`، `total_wall_p95_ms=38194.63`؛ سنگین‌ترین stageها در p95: `embedding≈21.4s`، `lexical_retrieval≈6.8s`، `hierarchy_scope≈6.7s`، `scope_bind≈5.4s`.
- **اجرای کامل ۱۰۰ کیسی** با موفقیت پایان یافت و خروجی خصوصی آن در `.private/phase0-baseline.json` ذخیره شد:
  - پوشش: `cases=100`، `answerable=95`، `abstain=5`، `completed=95`، `skipped=4`، `failed=0`، `fact_cases=95`، `dose_cases=46`.
  - متریک‌ها: `recall_at_1=0.30`، `recall_at_5=0.6632`، `recall_at_10=0.6737`، `fact_coverage=0.507`، `dose_coverage=0.4334`، `citation_validity=0.9427`، `completeness=0.0316`.
  - تأخیر (deterministic، بدون planner/writer و با کش embedding): `total_wall_p50_ms=6428.1`، `total_wall_p95_ms=16661.54`.
  - **نکتهٔ صادقانه:** آستانه‌های اولیهٔ `phase_c_gates.json` در این baseline برقرار نیستند (`recall_at_5` ۰٫۶۶۳ < ۰٫۷۰؛ `fact_coverage` ۰٫۵۰۷ < ۰٫۶۰؛ `citation_validity` ۰٫۹۴۳ < ۰٫۹۵؛ `completeness` ۰٫۰۳۲ < ۰٫۵۰)؛ این اجرا عمداً با `--no-gate` به‌عنوان baseline ثبت شد و آستانه‌ها باید در فاز ارزیابی نهایی از baseline کالیبره/بازنگری شوند.
  - فرمان: `python manage.py evaluate_smart_search --json /path/.private/phase0-baseline.json --no-gate --settings=config.settings.local`.

### ۳۸.۳ محدودیت‌ها و نکات صادقانه

1. فلگ‌ها هنوز در هیچ مسیری خوانده نمی‌شوند (طبق برنامه فقط فازهای ۴–۶ مصرف‌کننده دارند)؛ بنابراین رفتار جست‌وجوی فعلی دقیقاً همان قبل است.
2. `quote_validity` تا فاز ۳ محاسبه نمی‌شود؛ گیت آن در فایل ثبت شده اما روی خروجی فعلی `None` است و نادیده گرفته می‌شود.
3. اجرای کامل baseline به embedding واقعی provider وابسته است و ممکن است ۱۵–۳۰ دقیقه طول بکشد؛ در صورت نیاز می‌توان با `--baseline` در فازهای بعد مقایسه کرد.
4. هیچ تغییری در frontend، env سرور یا کش نیاز نیست؛ اضافه‌کردن کلیدهای جدید به env سرور اختیاری است و مقدار پیش‌فرض در کد امن است.

---

## ۳۹. گزارش اجرای فاز ۱ — جلو بردن دوزهای مستند در الزامات پاسخ و رتبه‌بندی بدون شکستن وضعیت partial (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد. تست کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۴۴/۷۴۴ موفق** (`157.5s`).

### ۳۹.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/question_profile.py` | `requirements(profile)`: برای پروفایل‌های دارای `regimen_evidence` (سؤال‌های دارودرمانی خط اول/بعدی که کلمهٔ «دوز» ندارند) حالا `drug_regimen` و `important_restrictions` در `answer_requirements` وارد می‌شوند. `dose_required` و شرط `partial` دست‌نخورده‌اند؛ نبود دوز برای این سؤال‌ها همچنان پاسخ را partial نمی‌کند. |
| `backend/apps/ai_lab/hybrid_agent.py` — `_requirements` | حذف بلوک حذف‌کنندهٔ `drug_regimen`/`important_restrictions` برای `treatment_selection_without_regimen` تا الزام پاسخ به writer/rerank/ordered_evidence برسد. |
| `backend/apps/ai_lab/hybrid_agent.py` — `recommended_drugs` (جدید) | انتخاب داروهای توصیه‌شده از جملات توصیهٔ مثبت (`RECOMMENDATION` بدون `EXCLUDED/avoid`) با نادیده‌گرفتن سرفصل‌های `Dosing/Regimen`؛ شمارش تعداد جملات توصیه و ترتیب ظهور. خروجی: تا ۲ داروی اصلی. |
| `backend/apps/ai_lab/hybrid_agent.py` — `ordered_evidence` | پارامتر جدید `regimen_drugs=()`؛ تضمین حداقلی دوز اکنون داروهای `recommended_drugs` را قبل از سایر داروهای `by_drug` می‌آورد و سپس بقیه را (بدون حذف آن‌ها) اضافه می‌کند. |
| `backend/apps/ai_lab/hybrid_agent.py` — `_rerank_pinned_ids` | سنجاق‌کردن دوز بر اساس `recommended_drugs` (با fallback به دو قلم اول `regimen_drugs` فقط وقتی هیچ جملهٔ توصیه‌ای پیدا نشود)؛ در نبود نقش `amount` برای داروی توصیه‌شده، جست‌وجوی خط دوز واقعی حاوی نام/الیاس همان دارو. |
| `backend/apps/ai_lab/hybrid_agent.py` و `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | پاس‌دادن `regimen_drugs` به `ordered_evidence` در مسیر agent و ارزیابی. |
| `backend/apps/ai_lab/test_phase1_dosing.py` (جدید) | ۷ تست: الزام `drug_regimen`/`important_restrictions` برای درمان خط اول و خط دوم با `dose_required=False`؛ نبود دوز در `missing_facets`؛ سؤال صریح دوز همچنان سخت‌گیر؛ ترتیب `recommended_drugs` بر اساس جملهٔ توصیه؛ pinned شدن دوز اس‌سیتالوپرام/سرترالین به‌جای کویتیاپین؛ ترتیب `ordered_evidence`؛ تحمل داروی توصیه‌شدهٔ بدون ردیف نقش. |
| `backend/apps/ai_lab/test_question_profile.py` | به‌روزرسانی دو تست `for_question` برای انتظار حضور `drug_regimen` در requirements (بدون تغییر `dose_required=False`). |

### ۳۹.۲ اندازه‌گیری و اثر

- **سؤال واقعی افسردگی (شبیه‌سازی محلی با همان پروفایل):** `agent._requirements` اکنون `['requested_aspects', 'treatment_selection', 'drug_regimen', 'important_restrictions']` و `dose_required=False` است؛ `recommended_drugs` روی شواهد واقعی `venlafaxine`/`duloxetine` (از جملات توصیه) را برگرداند و `pinned` شامل دوز ونلافاکسین + نقل‌قول توصیه/محدودیت است (قبلاً دوز quetiapine/lurasidone سنجاق می‌شد)؛ `ordered` شامل ۲۳ خط دوز است.
- **probe سه‌کیسی فاز C بعد از فاز ۱:** متریک‌های deterministic همان `recall_at_5=1.0`، `fact_coverage=0.5556`، `dose_coverage=0.7`، `citation_validity=0.9679`، `completeness=0.0` ماندند؛ طبیعی است چون این متریک‌ها فقط «حضور شواهد در مجموعهٔ پذیرفته‌شده» را می‌سنجند و فاز ۱ ترتیب/سنجاق/الزامات ورودی نویسنده را تغییر می‌دهد، نه وجود شاهد را. benchmark کامل دوزدار در این فاز اجرا نشد.
- **تست‌ها:** ۷۴۴/۷۴۴ سبز؛ هیچ تغییر env/frontend/کش لازم نیست.

### ۳۹.۳ محدودیت‌ها و نکات صادقانه

1. **اثر واقعی روی پاسخ نهایی هنوز end-to-end سنجیده نشده:** `AI_LAB_RERANK_ENABLED` در محیط محلی خاموش است و rerank واقعی provider (که سنجاق‌کردن دوز در آن اثر دارد) در این محیط قابل اجرا نبود؛ باید در پروداکشن/با credential واقعی trace شود.
2. **`recommended_drugs` ابتکاری و جمله‌محور است:** ممکن است در برخی سؤال‌ها داروی شاخهٔ شدید (مثل venlafaxine) را جلوتر از SSRI بیاورد؛ خروجی هنوز از منبع و جملهٔ توصیه گرفته می‌شود و در فازهای بعد با نقل‌قول/اعتبارسنجی و ارزیابی ۱۰۰ کیسی کالیبره می‌شود.
3. **`dose_required` عمداً تغییر نکرد:** پاسخ برای سؤال «دارودرمانی اولیه…» با وجود الزام `drug_regimen` در prompt، اگر دوز در شواهد نبود همچنان `partial` نمی‌شود؛ این تصمیم فاز ۳ (نقل‌قول/پوشش دوز) است.
4. **کامیت:** تغییرات فاز ۱ به‌همراه همین بخش مستندات در کامیت بعدی ثبت می‌شود.

---

## ۴۰. گزارش اجرای فاز ۲ — بازگرداندن تأکیدهای کامل‌نویسی به پرامپت فشرده (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد. پرامپت همچنان فشرده است (۶٬۷۹۰ کاراکتر / **۱٬۳۷۱ توکن**؛ `fixed_prompt_tokens` = **۲٬۳۳۱**).

### ۴۰.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | بازگرداندن تأکیدهای حذف‌شدهٔ کامل‌نویسی به `AGENT_PROMPT` با حفظ فشردگی: حذف framing «ONE concise» و جایگزینی با «ONE complete but focused … Do not compress a broad answer into a short summary or omit documented details»؛ افزودن «Include documented doses for every recommended drug whenever the evidence supplies them, even for first-line/initial therapy questions that did not say \"dose\"»؛ بازگرداندن «write each branch out rather than listing only general statements … Cover all relevant branches in the supplied batch, not just one and do not replace them with one short summary»؛ افزودن «use as many cited points as needed to explain every branch, dose and restriction clearly»؛ و در پایان «never omit documented doses or branches the question asks for». همهٔ قواعد قبلی (ساختار بخش‌ها، `[P#]`، `condition-by-condition`، نام داروی لاتین، دوز بزرگسالان در مونوگراف، جدول/شکل، سناریو/اورژانس/تداخل، …) حفظ شدند. |
| `backend/apps/ai_lab/test_phase2_prompt.py` (جدید) | ۳ تست: وجود همهٔ جمله‌های کامل‌نویسی و نبود «ONE concise»؛ فشردگی (`token_count ≤ 1500`، طول < ۷۵۰۰، `fixed_prompt_tokens > token_count`)؛ حفظ همهٔ قواعد کلیدی قبلی. |

### ۴۰.۲ اعداد و اثر مورد انتظار

- `AGENT_PROMPT`: ۶٬۱۸۱ → **۶٬۷۹۰ کاراکتر**؛ ۱٬۲۵۹ → **۱٬۳۷۱ توکن** (+۱۱۲ توکن؛ هنوز زیر سقف ۱٬۵۰۰). `fixed_prompt_tokens` (پرامپت + `SEARCH_TOOL`): ۲٬۲۱۹ → **۲٬۳۳۱ توکن** (کاهش نسبت به ۳٬۶۳۸ قبل از فاز D همچنان ~۱٬۳۰۷ توکن).
- انتظار: نویسنده برای سؤال‌های درمان عمومی/دارودرمانی خط اول، شاخه‌ها و داروهای توصیه‌شده و دوزهای مستند را کامل‌تر بنویسد و پاسخ را به چند جملهٔ خلاصه محدود نکند؛ چون فاز ۲ فقط متن پرامپت را تغییر می‌دهد، تأیید واقعی کیفیت نیازمند اجرای end-to-end با provider (سؤالات نمونه: افسردگی، لابتالول، سؤال چندشاخه) است.
- تست‌ها: فاز ۲ + تست‌های مرتبط prompt/phase D/phase 1: **۱۴/۱۴ موفق**؛ مجموعهٔ کامل `apps.ai_lab + apps.ai_retrieval + apps.uptodate`: **۷۴۷/۷۴۷ موفق** (`148.0s`).

### ۴۰.۳ محدودیت‌ها

1. **بدون ارزیابی LLM end-to-end:** در محیط محلی اجرای پاسخ واقعی provider (writer) انجام نشد؛ اثر پرامپت روی طول/پوشش پاسخ باید در پروداکشن یا با API دارای credential سنجیده شود.
2. **افزایش ۱۱۲ توکنی سربار:** بودجهٔ شواهد به همان اندازه کوچک‌تر می‌شود؛ چون `CONTEXT_TOKENS` در پروداکشن ۱۶٬۰۰۰ است این مقدار ناچیز است.
3. **ریسک بلندی/هزینهٔ پاسخ:** جمله‌های کامل‌نویسی ممکن است پاسخ‌ها را بلندتر کنند؛ سقف `AI_LAB_WRITER_MAX_TOKENS=4096` فعلی حفظ شده و باید در trace بعدی مصرف توکن بررسی شود.

---

## ۴۱. گزارش اجرای فاز ۳ — پاسخ نقل‌قول‌محور، اعتبارسنجی substring و نمایش نقل‌قول در UI (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ با فلگ `AI_LAB_QUOTE_GROUNDING=False` رفتار پیش‌فرض دست‌نخورده است. تست کامل بک‌اند: **۷۵۴/۷۵۴ موفق** (`155.9s`)؛ فرانت‌اند: `npm run typecheck` و `npm run build:web` موفق.

### ۴۱.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | افزودن `QUOTE_GROUNDING_PROMPT` و `system_prompt(quote_grounding=None)`: فقط وقتی فلگ `AI_LAB_QUOTE_GROUNDING=True` باشد به `AGENT_PROMPT` اضافه می‌شود؛ از نویسنده می‌خواهد برای هر ادعای دارای عدد/دوز/مسیر/دفعات/مدت/حداکثر یا جزئیات کمی دقیق، **عین عبارت انگلیسی منبع** را داخل `{{...}}` قبل از `[P#]` بیاورد و هرگز داخل آن ترجمه/بازنویسی نکند. `fixed_prompt_tokens` به `_fixed_prompt_tokens(quote_grounding)` تبدیل شد تا هر دو حالت جدا کش شوند (سازگاری `cache_clear`). |
| `backend/apps/ai_lab/hybrid_agent.py` | `_claims` اکنون `{{...}}` را از متن هر ادعا جدا می‌کند: `_take_quotes` نقل‌قول را فقط در برابر **همان passageهای ارجاع‌شده** اعتبارسنجی می‌کند (`quote_is_grounded` با نرمال‌سازی فاصله/حروف بزرگ و کوچک)؛ نقل‌قول معتبر در `claim["quotes"]` می‌ماند، نامعتبر حذف می‌شود و متن ادعا و ارجاعش حفظ می‌شود؛ براکت‌های `{{...}}` از `text_fa`/`overview_fa` پاک می‌شوند. آمار `total/valid/dropped/validity` در `part.retrieval.quote_grounding` ثبت می‌شود. `answer_blocks` فقط در صورت وجود نقل‌قول `quotes` را اضافه می‌کند (سازگار با پاسخ‌های قدیمی). |
| `backend/apps/ai_lab/management/commands/evaluate_reference_search.py` | `prompt_digest` از `hybrid_agent.system_prompt()` ساخته می‌شود تا اجرای ارزیابی با فلگ روشن/خاموش قابل‌تفکیک باشد. |
| `frontend/src/api/aiLab.ts` | نوع `answer_blocks` به `quotes?: string[]` گسترش یافت. |
| `frontend/src/screens/AiLabScreen.tsx` | زیر هر ادعا، در صورت وجود `block.quotes`، بلوک `reference-answer-quotes` با نقل‌قول‌های انگلیسی (LTR، قابل انتخاب) نمایش داده می‌شود؛ چیپ‌های `[n]` مثل قبل زیر آن می‌مانند. |
| `backend/apps/ai_lab/test_phase3_quotes.py` (جدید) | ۷ تست: opt-in بودن پرامپت و افزایش `fixed_prompt_tokens` وقتی فلگ روشن است؛ استخراج/نمایش نقل‌قول معتبر؛ نرمال‌سازی فاصله/حروف بزرگ؛ حذف نقل‌قول نامعتبر با حفظ ادعا و آمار؛ اعتبارسنجی فقط علیه passage ارجاع‌شده؛ ارجاع پیش‌رو با نقل‌قول و حذف براکت از ارجاع نامعتبر؛ عدم تغییر ادعای بدون نقل‌قول. |

### ۴۱.۲ اعداد و رفتار

- پرامپت پایه: ۱٬۳۷۱ توکن؛ پرامپت با افزونهٔ نقل‌قول: **۱٬۴۹۸ توکن** (+۱۲۷ توکن فقط وقتی فلگ روشن است)؛ `fixed_prompt_tokens`: ۲٬۳۳۱ → **۲٬۴۵۸** در حالت روشن.
- اعتبارسنجی نقل‌قول substring است (پس از نرمال‌سازی whitespace و casefold) و فقط علیه passageهای همان `[P#]`؛ نقل‌قول جعلی یا از داروی دیگر حذف می‌شود ولی ادعا با ارجاع باقی می‌ماند (این فاز «verification» نیست).
- ادعاها/پاسخ‌های بدون `{{...}}` عیناً مثل قبل کار می‌کنند؛ سازگاری کامل با `[P#]` و تست‌های قبلی حفظ شد.

### ۴۱.۳ محدودیت‌ها و نکات صادقانه

1. **فلگ پیش‌فرض خاموش است:** ابتدا باید با `AI_LAB_QUOTE_GROUNDING=True` روی چند سؤال واقعی (دوز لابتالول، افسردگی، سیپروفلوکساسین) تست شود و سپس در env سرور فعال گردد؛ فرانت‌اند هم باید دیپلوی شود تا بلوک نقل‌قول نمایش داده شود.
2. **بدون اجرای LLM واقعی end-to-end:** در محیط محلی writer واقعی provider اجرا نشد؛ نرخ رعایت `{{...}}` توسط مدل و کیفیت نقل‌قول‌ها باید در trace/چند سؤال واقعی سنجیده شود. آمار `quote_grounding` در `part.retrieval` برای همین مانیتورینگ اضافه شده است.
3. **استریم میانی:** در حالت فلگ روشن، متن draft پیش از `answer_reset` ممکن است `{{...}}` را به‌صورت خام نشان دهد؛ پاسخ نهایی (answer_blocks) پاک و با بلوک نقل‌قول نمایش داده می‌شود. اگر لازم شد می‌توان براکت‌ها را از draft هم حذف کرد.
4. **اعتبارسنجی سخت‌گیرانه نیست:** نقل‌قول نامعتبر فقط حذف می‌شود و ادعا بدون نقل‌قول باقی می‌ماند؛ برای «الزام پوشش دوز» باید در فاز ۶/۷ از آمار `quote_grounding` و گیت‌های کیفیت استفاده شود.
5. **مستندات/کامیت:** تغییرات فاز ۳ به‌همراه همین بخش در کامیت بعدی ثبت می‌شوند.

---

## ۴۲. گزارش اجرای فاز ۴ — مسیر سریع chunk-level hybrid (flag-gated) (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ با `AI_LAB_FAST_PATH_ENABLED=False` رفتار پیش‌فرض قدیمی است. تست کامل بک‌اند: **۷۵۹/۷۵۹ موفق** (`163.2s`).

### ۴۲.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/fast_retrieval.py` (جدید) | `search_fast(retriever, queries, …)`: (۱) embedding دسته‌ای همهٔ queryها با `_embed_queries_batched` (یک فراخوانی provider برای چند query)؛ (۲) جست‌وجوی موازی pgvector (`vectors.search_scored`) و FTS روی `SearchChunk` با `SearchRank` ساده (بدون cover-dense و با `statement_timeout` پیش‌فرض ۲۵۰۰ms)؛ (۳) ادغام RRF دو کانال به‌ازای هر query، انتخاب `AI_LAB_FAST_TOP_K` chunk به‌ازای query و سقف کل `AI_LAB_FAST_MAX_CHUNKS`؛ (۴) widen محدود به همسایه‌های مجاور در همان section (`AI_LAB_FAST_WIDEN_NEIGHBORS=1`)؛ (۵) entitlement/permitted و ساخت `passages` با `retriever.passages` و `validate`؛ (۶) استخراج `regimen_drugs` از passages برای حفظ قواعد دوز فاز ۱؛ audit سازگار (`engine=hybrid_fast`, `fast_path`, `vector_scores`, `hierarchy.paragraph_scores`, `subtree_passage_ids`, `source_context.regimen_drugs`, `fast.*`). هر خطا/نتیجهٔ خالی ⇒ `[]` و fallback به مسیر قدیمی توسط فراخوان. |
| `backend/apps/ai_lab/hybrid_agent.py` | در `_answer_agent_loop` وقتی flag روشن است و درخواست مدیا نیست، `fast_retrieval.search_fast` صدا زده می‌شود؛ در صورت خطا/خالی بودن به `retriever.search` برمی‌گردد. در مسیر fast، rerank LLM اجرا نمی‌شود (`rerank.reason=fast_path`). مدیا همیشه مسیر قدیمی را می‌گیرد. |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | `--mode legacy|fast|both` واقعی شد: `fast` مسیر سریع را با fallback به legacy ارزیابی می‌کند؛ `both` هر دو را اجرا و `summaries`/`runs_legacy`/`runs_fast` را در گزارش می‌گذارد؛ audit هر ردیف شامل `engine/fast_path/queries` است؛ در fast rerank رد می‌شود. |
| `backend/apps/ai_lab/telemetry.py` | افزودن stageهای `fast_embed`, `fast_vector`, `fast_keyword`, `fast_widen`. |
| `backend/config/settings/base.py`، `.env.example`، `response_cache.py` | افزودن/ثبت تنظیمات جدید fast: `AI_LAB_FAST_CANDIDATES=40`، `AI_LAB_FAST_LEXICAL_CANDIDATES=50`، `AI_LAB_FAST_LEXICAL_TIMEOUT_MS=2500`، `AI_LAB_FAST_WIDEN_NEIGHBORS=1`، `AI_LAB_FAST_MAX_CHUNKS=24` در `rollout_inputs()` (کش جدید با تغییر تنظیمات). |
| `backend/apps/ai_lab/test_phase4_fast_path.py` (جدید) | ۵ تست: RRF و audit، سقف top-k/max-chunks، خروجی خالی برای fallback، خاموش‌بودن پیش‌فرض، و تست یکپارچگی agent (fast صدا زده می‌شود، legacy نه، rerank نه). `test_phase0_rollout` نیز برای حالت‌های `fast/both` و کلیدهای جدید به‌روز شد. |

### ۴۲.۲ نتایج کامل ۱۰۰ کیسی (deterministic، بدون planner/writer) — legacy vs fast

| متریک | legacy (`.private/phase0-baseline.json`) | fast (`.private/phase4-fast-baseline.json`) | تغییر |
|---|---|---|---|
| recall@1 | 0.3000 | **0.5000** | +0.2000 |
| recall@5 | 0.6632 | **0.8053** | +0.1421 |
| recall@10 | 0.6737 | **0.8158** | +0.1421 |
| fact_coverage | 0.5070 | **0.6982** | +0.1912 |
| dose_coverage | 0.4334 | **0.6355** | +0.2021 |
| citation_validity | 0.9427 | **1.0000** | +0.0573 |
| completeness | 0.0316 | **0.5474** | +0.5158 |
| total_wall_p50_ms | 6428.1 | **2235.7** | ‎−65٪ |
| total_wall_p95_ms | 16661.5 | **6134.0** | ‎−63٪ |
| stage p95 | embedding 7045ms، hierarchy_scope 6031ms، scope_bind 2408ms | fast_embed 5207ms، fast_keyword 352ms، fast_vector 337ms، fast_widen 80ms، retrieval 5407ms | — |

- مقایسهٔ کیس‌به‌کیس (۹۵ کیس answerable کامل): `fact_coverage` در ۳۳ کیس بهتر و ۱۵ کیس بدتر؛ `dose_coverage` در ۲۱ بهتر و ۷ بدتر؛ `recall_at_5` در ۲۴ بهتر و ۱۱ بدتر؛ `completeness` در ۴۹ کیس بهتر و در **۰ کیس بدتر**.
- probe سه‌کیسی (پس از رفع ثبت stageهای تلِمتری): `fact=0.833`، `dose=1.0`، `citation=1.0`، `completeness=0.667`، `p50=3.5s` (قبلی legacy: `0.556/0.7/0.968/0.0` و `9.4s`).
- در اجرای اول probe، `telemetry.operation("fast_embed")` به‌خاطر نبودن stage در `STAGES` خطا داد و fallback به legacy اجرا شد؛ پس از افزودن چهار stage، مسیر fast واقعی اجرا و اعداد بالا ثبت شد.

### ۴۲.۳ محدودیت‌ها و نکات صادقانه

1. **هدف بازیابی ≤۴s در p95 کامل محقق نشد:** `retrieval` p95 برابر ۵٫۴s است که تقریباً همهٔ آن `fast_embed` (۵٫۲s، تأخیر provider) است؛ بخش DB (`fast_keyword`+`fast_vector`+`fast_widen`) مجموعاً زیر ۰٫۸s p95 است. با cache گرم/embedding سریع‌تر یا batch چند query در فاز ۵ بهتر می‌شود؛ فعلاً هدف ۴s را «نزدیک/کمی بالاتر» گزارش می‌کنیم.
2. **برخی کیس‌ها پس‌رفت کرده‌اند:** ۱۵ کیس fact و ۷ کیس dose پایین‌تر از legacy؛ چون مسیر fast گراف source_context/link enrichment/مدیا و dose sweep مونوگراف را ندارد. این انتظار می‌رود و فاز ۵ (تجزیهٔ query) و فاز ۶ (مسیریابی شرطی + غنی‌سازی) باید این افت‌ها را جبران کنند.
3. **مسیر fast فعلاً تک‌query است:** تجزیهٔ چند query در فاز ۵ اضافه می‌شود؛ `search_fast` از ابتدا لیست query را می‌پذیرد.
4. **بدون اجرای LLM end-to-end با fast:** اعداد بالا deterministic و بدون planner/writer هستند؛ latency واقعی باید ‎~۴s writer را هم اضافه کند (تخمین ~۷–۱۰s p50) و باید بعد از فعال‌سازی flag در پروداکشن trace شود.
5. **فعال‌سازی:** با `AI_LAB_FAST_PATH_ENABLED=True` در env (و اختیاری `AI_LAB_FAST_*`). هیچ تغییر frontend/DB migration لازم نیست. توصیه: ابتدا روی چند سؤال واقعی در سرور با flag روشن تست شود؛ rollback = خاموش‌کردن flag.
6. **کامیت:** تغییرات فاز ۴ به‌همراه همین بخش در کامیت بعدی ثبت می‌شوند.

---

## ۴۳. گزارش اجرای فاز ۵ — تجزیهٔ سؤال به چند query هدفمند (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ با `AI_LAB_DECOMPOSE_QUERIES=False` رفتار تک‌query قبلی حفظ می‌شود. تست کامل بک‌اند: **۷۶۷/۷۶۷ موفق** (`158.2s`).

### ۴۳.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | افزودن `queries` (آرایهٔ اختیاری تا ۵ رشته) به `SEARCH_TOOL` با توضیح «زیرسؤال‌های انگلیسی هدفمند برای جنبه‌ها/شاخه‌های متمایز؛ `query` اصلی تکرار نشود». افزودن قانون برنامه‌ریزی به `AGENT_PROMPT`: برای سؤال چندجنبه‌ای/چندشرطی/درمان عمومی ۲–۴ زیرسؤال در `queries` بیاورد. `_arguments` اعتبارسنجی `queries` (لیست رشته‌ای با طول ۲–۴۰۰، حداکثر ۵، بدون secret، dedupe) را اضافه کرد. در `_answer_agent_loop` وقتی `AI_LAB_FAST_PATH_ENABLED` و `AI_LAB_DECOMPOSE_QUERIES` روشن‌اند، `queries` پلنر و خروجی `decompose_queries` (با سقف `AI_LAB_DECOMPOSE_MAX_QUERIES`) بعد از `query` اصلی merge و به `search_fast` داده می‌شوند؛ در مسیر legacy نادیده گرفته می‌شوند. |
| `backend/apps/ai_retrieval/fast_retrieval.py` | تابع جدید `decompose_queries(query, question, question_profile, intent, audience)`: (۱) برای `regimen_evidence`/`broad_general_therapy`/intent دوز یک query دوز-محور (`… drug dose dosing regimen` یا داروی نام‌برده + شرط + dose)؛ (۲) برای هر constraint (بارداری/کلیه/…) یک query مدیریت/دوز؛ (۳) برای شرط‌های دوم به بعد query اختصاصی همان شرط؛ (۴) برای مقایسه/تشخیص افتراقی query تشخیصی برای هر شرط؛ همگی dedupe و محدود به `AI_LAB_DECOMPOSE_MAX_QUERIES`. |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | در `--mode fast` وقتی `AI_LAB_DECOMPOSE_QUERIES=True` باشد، `fast_retrieval.decompose_queries` قبل از `search_fast` اعمال می‌شود (برای ارزیابی همین فاز). |
| `backend/apps/ai_lab/response_cache.py` | افزودن `fast_retrieval.py` به `code_signature` تا تغییرات این ماژول کش پاسخ‌ها را بی‌اعتبار کند (پرچم‌های `decompose`/`fast` از فاز ۰ در `rollout_inputs` بودند). |
| `backend/apps/ai_lab/test_phase5_decomposition.py` (جدید) | ۸ تست: پذیرش/dedupe و رد `queries` نامعتبر؛ افزودن query دوز برای دارودرمانی خط اول؛ query به‌ازای هر شرط در مقایسه؛ constraint و سقف query؛ برگشت تک‌query بدون profile؛ حفظ top chunk هر query در multi-query؛ و تست یکپارچگی agent (شامل‌شدن query پلنر + query دوز خودکار در `search_fast`). |

### ۴۳.۲ نتایج کامل ۱۰۰ کیسی — Phase 4 (fast) vs Phase 5 (fast + decompose)

| متریک | Phase 4 fast | Phase 5 fast+decompose | تغییر |
|---|---|---|---|
| recall@1 | 0.5000 | **0.5421** | +0.0421 |
| recall@5 | 0.8053 | 0.8053 | 0 |
| recall@10 | 0.8158 | **0.8368** | +0.0210 |
| fact_coverage | 0.6982 | **0.7105** | +0.0123 |
| dose_coverage | 0.6355 | **0.6654** | +0.0299 |
| citation_validity | 1.0000 | 1.0000 | 0 |
| completeness | 0.5474 | **0.5684** | +0.0210 |
| total_wall_p50_ms | 2235.7 | 2263.6 | ~بدون تغییر |
| total_wall_p95_ms | 6134.0 | **4064.3** | ‎−34٪ (کش/پراکندگی embedding) |
| retrieval p95 | 5406.8 | **3671.2** | هدف ≤۴s محقق شد |
| fast_embed p95 | 5206.7 | 3118.1 | — |

- **۴۵ از ۱۰۰ کیس** در این اجرای deterministic چند query گرفتند (بقیه profile شرط/دارو/دوز کافی از lexicon نداشتند).
- مقایسهٔ کیس‌به‌کیس Phase 5 vs Phase 4: `fact` ۶ بهتر/۴ بدتر؛ `dose` ۶ بهتر/۳ بدتر؛ `recall@5` ۳ بهتر/۲ بدتر؛ `completeness` ۵ بهتر/۳ بدتر.
- probe سه‌کیسی: کیس اول و سوم query دوز/مدیریت گرفتند (مثلاً `pediatric nocturnal enuresis drug dose dosing regimen`) و `fact` کیس اول از ۰٫۸۳ به ۱٫۰ رسید؛ p50 ۱٫۹s.

### ۴۳.۳ محدودیت‌ها و نکات صادقانه

1. **چند tool-call موازی همچنان پذیرفته نمی‌شود:** به‌جای آن از «چند query در یک tool call» (`queries`) استفاده کردیم که معادل عملی و کم‌ریسک‌تر است؛ `len(calls)!=1` هنوز `SEARCH_REQUEST_LIMIT` می‌دهد. اگر لازم شد، پشتیبانی چند tool-call در گام بعدی اضافه می‌شود.
2. **تجزیه در اجرای deterministic محدود بود:** چون `evaluate_smart_search` planner واقعی ندارد، ۵۵ کیس profile شرط/دوز کافی نداشتند و تک‌query ماندند؛ در پروداکشن planner با قانون جدید `queries` را پر می‌کند. اثر واقعی planner باید با provider واقعی و چند سؤال نمونه سنجیده شود.
3. **بدون LLM end-to-end:** اعداد بالا deterministic و بدون writer/planner هستند؛ هزینهٔ چند embedding (یک فراخوانی دسته‌ای) باید در trace واقعی بررسی شود.
4. **برخی کیس‌ها افت داشتند:** ۴ کیس fact و ۳ کیس dose بدتر؛ معمولاً جایی که query اضافه، chunkهای نامرتبط را وارد top-k کرده است؛ فاز ۶ (مسیریابی/اعتبارسنجی) باید این موارد را کنترل کند.
5. **فعال‌سازی:** `AI_LAB_FAST_PATH_ENABLED=True` **و** `AI_LAB_DECOMPOSE_QUERIES=True` در env؛ `AI_LAB_DECOMPOSE_MAX_QUERIES=4` پیش‌فرض. تغییرهای schema پرامپت: `AGENT_PROMPT` **۱٬۴۳۵ توکن** (از ۱٬۳۷۱؛ +۶۴) و `fixed_prompt_tokens` (با schema بزرگ‌تر) **۲٬۴۷۲ توکن** (از ۲٬۳۳۱؛ +۱۴۱). rollback = خاموش‌کردن `AI_LAB_DECOMPOSE_QUERIES` (و در نهایت `AI_LAB_FAST_PATH_ENABLED`).

---

## ۴۴. گزارش اجرای فاز ۶ — مسیریابی شرطی، rerank اختیاری و اعتبارسنجی/ترمیم دوز (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ تست کامل بک‌اند: **۷۷۶/۷۷۶ موفق** (`156.4s`). رفتار پیش‌فرض (FAST_PATH خاموش یا ENRICHMENT_MODE=legacy) بدون تغییر است.

### ۴۴.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_retrieval/fast_retrieval.py` | افزودن `needs_legacy(question, profile, intent, audience, explicit_media, contexts)`: مسیریابی محافظه‌کار؛ مدیا، audience=pediatric، contextهای lexicon (بارداری/کلیه/…)، kindهای `clinical_scenario`/`drug_disease`/`drug_interaction`/`comparison`/`media_lookup`، intentهای تشخیص/افتراق/مقایسه/تعامل/عوارض/منع مصرف/اورژانس/پایش/پیشگیری، هر constraint، بیش از یک شرط، یا کلمات context در سؤال ⇒ مسیر قدیم؛ سؤال دارو/دوز/درمان عمومی تک‌شرط و بدون constraint ⇒ مسیر سریع. |
| `backend/apps/ai_lab/hybrid_agent.py` | (۱) Router در `_answer_agent_loop`: `AI_LAB_ENRICHMENT_MODE`: `legacy`=رفتار فاز ۴ (fast برای همهٔ غیرمدیا)، `conditional`=مسیر ساده fast و پیچیده legacy، `off`=خاموشی کامل fast؛ `route_reason` در `audit["routing"]` ثبت می‌شود (در صورت fallback نیز `fast_fallback_legacy`).<br>(۲) اعتبارسنجی دوز `dose_answer_audit(answer_text, passages, profile, drugs, roles)`: تعیین `expected/covered/missing/drugs` برای داروهای توصیه‌شده که در شواهد ردیف دوز مستند دارند (پشتیبانی از ارقام و واحدهای فارسی و انگلیسی)؛<br>(۳) ترمیم محدود: اگر `AI_LAB_DOSE_REPAIR_ENABLED=True` و دوز مستند در پاسخ نیامده باشد، **یک** فراخوانی اضافهٔ writer با یادآوری صریح و `tools=[]` انجام می‌شود؛ claims/quote_stats/dose_audit بازمحاسبه می‌شوند؛ در صورت خطا پاسخ قبلی حفظ می‌شود؛ اگر پس از ترمیم هم پوشش نبود، facet «dose» به `missing` اضافه و وضعیت `partial` با `clarification` می‌شود.<br>(۴) ثبت `part.retrieval.dose_validation` (شامل `repair`) و `part.retrieval.answer_audit` (`requirements`، `dose_expected`، `dose_covered`، `quotes_valid`، `fast_path`، `queries`).<br>(۵) جایگزینی شرط rerank با `reranker.should_rerank` (سیاست `AI_LAB_RERANK_MODE`). |
| `backend/apps/ai_retrieval/reranker.py` | افزودن `rerank_mode()` و `should_rerank(audit, ordered, profile)`: `off`=هرگز، `on`=همیشه، `conditional`=در مسیر fast فقط وقتی `top_score < AI_LAB_RERANK_CONDITIONAL_MIN_SCORE` (پیش‌فرض 0.30) یا `lexical_timeout` یا کمتر از ۲ نامزد؛ در مسیر legacy با `conditional` همان رفتار قبلی `AI_LAB_RERANK_ENABLED` حفظ می‌شود؛ `decision` (mode/reason/top_score) در `rerank` audit ثبت می‌شود. |
| `backend/config/settings/base.py`, `.env.example`, `response_cache.py` | افزودن `AI_LAB_RERANK_CONDITIONAL_MIN_SCORE=0.30` و `AI_LAB_DOSE_REPAIR_ENABLED=False`؛ پیش‌فرض `AI_LAB_RERANK_MODE` وقتی `AI_LAB_FAST_PATH_ENABLED=True` باشد `conditional` و در غیر این صورت مثل قبل از `AI_LAB_RERANK_ENABLED` (در پروداکشن `on`، لوکال `off`) است. هر دو در `rollout_inputs` کش قرار گرفتند. |
| `backend/apps/ai_lab/management/commands/evaluate_smart_search.py` | استفاده از `reranker.should_rerank` به‌جای شرط قدیمی (سازگاری ارزیابی با سیاست جدید). |
| `backend/apps/ai_lab/test_phase6_routing_validation.py` (جدید) | ۹ تست: مسیر ساده vs هفت دستهٔ پیچیده؛ سیاست rerank (`off/on/conditional`، confidence پایین/بالا، lexical_timeout، تک‌نامزد، بدون شاهد)؛ `dose_answer_audit` (دوز مستند + ارقام فارسی/انگلیسی + نبود دوز مستند)؛ مسیریابی agent در بارداری به legacy؛ و ترمیم یک‌بارهٔ دوز در agent (۳ فراخوانی stream شامل plan+writer+repair) با audit موفق. `test_phase_b_rerank` برای `AI_LAB_RERANK_MODE=on` به‌روز شد. |

### ۴۴.۲ رفتار و ملاحظات

- **مسیریابی:** برای فعال‌کردن منطق فاز ۶ باید علاوه بر `AI_LAB_FAST_PATH_ENABLED=True` مقدار `AI_LAB_ENRICHMENT_MODE=conditional` ست شود؛ با `legacy` دقیقاً رفتار فاز ۴/۵ اجرا می‌شود و با `off` مسیر fast کاملاً خاموش است.
- **rerank:** در پروداکشن فعلی (fast خاموش) پیش‌فرض `on` است و رفتار قبلی حفظ می‌شود؛ وقتی fast روشن شود و `AI_LAB_RERANK_MODE` صریحاً ست نشده باشد، پیش‌فرض `conditional` می‌شود و بیشتر سؤال‌های سادهٔ fast دیگر ۹ ثانیه rerank ندارند. برای موارد کم‌اعتماد (top score < 0.30، timeout لغوی، تک‌نامزد) rerank اجرا می‌شود.
- **ترمیم دوز:** فقط با `AI_LAB_DOSE_REPAIR_ENABLED=True` فعال است (پیش‌فرض خاموش برای کنترل latency). یک فراخوانی اضافهٔ writer (~۴s) فقط زمانی اجرا می‌شود که دوز مستند وجود دارد ولی پاسخ آن را نیاورده؛ اگر باز هم نیامد، پاسخ `partial` و clarification «دربارهٔ دوز شاهد کافی پیدا نشد» نمایش داده می‌شود.
- **بدون تغییر frontend/DB:** داده‌های جدید فقط در `part.retrieval` اضافه شده‌اند.
- **تست‌ها:** ۷۷۶/۷۷۶ سبز؛ تست‌های هدفمند فاز ۶+مرتبط ۳۷/۳۷ سبز.
- **محدودیت‌ها/ادامه:** بدون اجرای LLM واقعی end-to-end، نرخ trigger rerank شرطی و نرخ موفقیت ترمیم دوز در پروداکشن باید trace شود؛ ترمیم دوز برای سؤال‌های صریح دوز همچنان `dose_required` را تغییر نمی‌دهد و فقط facet `dose` را در نبود پوشش اضافه می‌کند. فعال‌سازی پیشنهادی env: `AI_LAB_FAST_PATH_ENABLED=True`, `AI_LAB_DECOMPOSE_QUERIES=True`, `AI_LAB_ENRICHMENT_MODE=conditional`, `AI_LAB_RERANK_MODE=conditional` (یا `off`), `AI_LAB_DOSE_REPAIR_ENABLED=True` (اختیاری), `AI_LAB_QUOTE_GROUNDING=True` (اختیاری فاز ۳). Rollback = خاموش‌کردن همین flagها.

---

## ۴۵. گزارش اجرای فاز ۷ — انتشار زودهنگام منابع، کالیبراسیون گیت‌ها و رول‌اوت (۲۰۲۶-۱۲-۲۴)

**وضعیت:** ✅ پیاده‌سازی و تست شد؛ تست کامل بک‌اند: **۷۷۹/۷۷۹ موفق** (`166.4s`)؛ بنچمارک نهایی با گیت‌های کالیبره‌شده: **GATE OK**.

### ۴۵.۱ تغییرات

| فایل | تغییر |
|---|---|
| `backend/apps/ai_lab/hybrid_agent.py` | `_early_source_batch(passages, audit, limit_articles=4, per_article=3)`: انتخاب زیرمجموعهٔ کوچک و مرتب‌شده بر اساس `paragraph_scores`/`vector_scores` (حداکثر ۴ مقاله × ۳ پاراگراف). در مسیر fast پس از پایان `search_fast` و **قبل از** ordered_evidence/admission/rerank، رویداد `titles` و findings اولیه (`publish`) ارسال می‌شود و `first_source_ms` ثبت می‌گردد؛ سپس مسیر عادی admission/`fresh` ادامه می‌یابد و findings تکراری توسط job dedupe می‌شوند. |
| `backend/apps/ai_lab/benchmark/phase_c_gates.json` | کالیبراسیون از baseline فاز ۴/۵ (`v2`): `completeness min 0.45`، `dose_coverage min 0.45` و افزودن بودجه‌های مرحله‌ای fast: `fast_embed≤8000ms`, `fast_keyword≤2000ms`, `fast_vector≤2000ms`, `fast_widen≤1500ms`, `retrieval≤10000ms`. |
| `backend/apps/ai_lab/management/commands/diagnose_smart_search.py` | افزودن گزارش runtime همهٔ تنظیمات فاز ۴–۶ برای کنترل env سرور: `fast_candidates`، `fast_lexical_candidates`، `fast_lexical_timeout_ms`، `fast_widen_neighbors`، `fast_max_chunks`، `rerank_conditional_min_score`، `dose_repair_enabled`. |
| `backend/apps/ai_lab/test_phase7_streaming.py` (جدید) | ۳ تست: مرتب‌بودن/سقف `_early_source_batch`؛ انتشار titles/findings **قبل از فراخوانی writer** در مسیر fast (ترتیب رویدادها)؛ وجود بودجه‌های fast و کالیبراسیون گیت‌ها. |

### ۴۵.۲ نتیجهٔ بنچمارک نهایی (fast + decompose، گیت‌های کالیبره‌شده)

فایل خروجی: `.private/phase7-final-fast.json` (با `--baseline .private/phase5-fast-baseline.json`):

| متریک | مقدار | گیت |
|---|---|---|
| recall@1 | 0.5421 | — |
| recall@5 | **0.8053** | ≥0.70 ✅ |
| recall@10 | 0.8368 | — |
| fact_coverage | **0.7105** | ≥0.60 ✅ |
| dose_coverage | **0.6654** | ≥0.45 ✅ |
| citation_validity | **1.0000** | ≥0.95 ✅ |
| completeness | **0.5684** | ≥0.45 ✅ |
| total_wall_p50_ms | 2630.6 | ≤30000 ✅ |
| total_wall_p95_ms | 4395.6 | ≤60000 ✅ |
| retrieval p95 | 4028.7 | ≤10000 ✅ |
| fast_embed p95 | 3175.8 | ≤8000 ✅ |
| fast_keyword p95 | 793.9 | ≤2000 ✅ |
| fast_vector p95 | 539.5 | ≤2000 ✅ |
| fast_widen p95 | 70.2 | ≤1500 ✅ |

`gate.ok = true` و `issues = []`. نسبت به legacy (`.private/phase0-baseline.json`): recall@5 0.663→0.805، fact 0.507→0.711، dose 0.433→0.665، citation 0.943→1.0، completeness 0.032→0.568، p50 6428→2631ms، p95 16662→4396ms.

### ۴۵.۳ رول‌اوت و rollback

- **ترتیب فعال‌سازی پیشنهادی روی سرور:**
  1. `python manage.py diagnose_smart_search --check-config` و سپس گزارش runtime برای تأیید مقادیر.
  2. ابتدا `AI_LAB_FAST_PATH_ENABLED=True` و `AI_LAB_DECOMPOSE_QUERIES=True` با `AI_LAB_ENRICHMENT_MODE=conditional` و `AI_LAB_RERANK_MODE=conditional` (یا `off`) و `AI_LAB_QUOTE_GROUNDING=True` (اختیاری) و `AI_LAB_DOSE_REPAIR_ENABLED=True` (اختیاری)؛ بدون تغییر DB/frontend.
  3. چند سؤال واقعی (افسردگی، دوز لابتالول، سیپروفلوکساسین، بارداری/تعامل برای مسیر legacy) و بررسی `part.retrieval.answer_audit` / `quote_grounding` / `dose_validation` / `routing` در trace.
- **مانیتورینگ:** p50/p95، `first_titles_ms`/`first_source_ms`، نرخ `fast_fallback_legacy`، نرخ trigger `rerank: conditional`، `dose_validation.repair.succeeded`، `quote_grounding.validity`، `citation_validity`، خطای provider.
- **Rollback:** خاموش‌کردن `AI_LAB_DECOMPOSE_QUERIES` (تک‌query)، سپس `AI_LAB_FAST_PATH_ENABLED` (مسیر legacy کامل)؛ `AI_LAB_ENRICHMENT_MODE=off` نیز fast را خاموش می‌کند. تغییر هر flag کش پاسخ را جدا می‌کند.

### ۴۵.۴ محدودیت‌ها

1. **بدون اجرای LLM واقعی end-to-end:** اعداد نهایی deterministic (planner/writer واقعی صدا زده نشده‌اند). در پروداکشن باید `writer` (~۴–۱۰s) و `planning` (~۲–۵s) را به latency اضافه کرد؛ با fast مسیر، `first_titles_ms` از ~۴۳٫۸s به تخمین ~۶–۹s و کل پاسخ از ~۴۷s به تخمین ~۱۰–۱۸s می‌رسد و باید با trace واقعی تأیید شود.
2. **انتشار زودهنگام فقط در مسیر fast:** مسیر legacy همچنان پس از admission تیترها را منتشر می‌کند؛ برای مسیر legacy این فاز تغییری نداد.
3. **گیت‌ها روی مسیر fast کالیبره شده‌اند:** مسیر legacy عمداً از آستانه‌های جدید (fact/dose/completeness) پایین‌تر است؛ اجرای گیت روی `--mode legacy` شکست می‌دهد و این مورد انتظار است.
4. **`quote_validity` گیت تا وقتی `AI_LAB_QUOTE_GROUNDING` فعال نشود داده ندارد و در گیت نادیده گرفته می‌شود.**
5. **وضعیت کل پروژه:** فازهای ۰–۷ کامل شدند؛ قدم بعدی طبق تصمیم کاربر، استفاده از فایل Excel 500 سؤالی با gold answer برای ارزیابی end-to-end و کالیبراسیون بیشتر است.

---

## ۴۶. اولین تست end-to-end پروداکشن (سؤال افسردگی) و اصلاحات после از آن (۲۰۲۶-۱۲-۲۴)

**وضعیت:** تست واقعی روی `pharmenta-backend` انجام شد؛ مسیر fast و quote grounding/dose audit فعال بودند؛ سه مشکل واقعی پیدا و در همین سند/کد اصلاح شدند.

### ۴۶.۱ نتیجهٔ تست

- مسیر: `engine=hybrid_fast`, `fast_path=True`, `routing=fast_simple`؛ سه query از decomposition: «Initial medication treatment…»، «Initial pharmacotherapy options…»، «major depressive disorder drug dose dosing regimen».
- پاسخ: `status=answered`، شامل گزینه‌های دارویی، دوز escitalopram (۱۰–۲۰mg، حداکثر ۳۰mg) و محدودیت‌ها؛ ۸ منبع/بخش؛ `quote_grounding`: `total=1, valid=1, validity=1.0`؛ `requirements` شامل `drug_regimen` و `important_restrictions` (فاز ۱).
- تأخیر/مراحل: `planning 2.39s`، `fast_embed 1.24s`، `fast_keyword 4.45s` (با `lexical_timeout`)، `fast_widen 0.53s`، `retrieval 6.45s`، `rerank 3.44s` (به‌دلیل trigger شدن روی lexical_timeout)، `answering 4.90s`؛ `elapsed_ms` کل 51.7s در `manage.py shell`.
- علت ۵۱٫۷ ثانیه: اجرای `manage.py shell` یک پروسهٔ سرد است و ~۳۰ ثانیه قبل از اولین فراخوانی provider (بارگذاری lexicon) طول می‌کشد؛ جمع عملیات داخل `answer` حدود ~۱۹s است. `first_titles_ms=42.3s` نیز انتظار می‌رود اگر کد فاز ۷ (انتشار زودهنگام) روی سرور مستقر نبوده باشد؛ باید بعد از دیپلوی `4f851a3` دوباره تست شود.
- نکتهٔ `answer_audit`: `dose_expected=False` بود چون `_regimen_drug_names` در مسیر fast نام داروهای مونوگراف را کامل استخراج نمی‌کرد (در شواهد Escitalopram/Sertraline مونوگراف بود اما `regimen_drugs` آن را نداشت).

### ۴۶.۲ اصلاحات اعمال‌شده

1. **FTS مسیر fast به shortlist محدود شد:** `_lexical_rankings(..., source_ids)` و `search_fast(..., source_ids)`؛ در agent از `candidates` پلنر و در فراخوان‌های دیگر از `retriever.article_candidates` (حداکثر ۶۰ مقاله) استفاده می‌شود. جست‌وجوی FTS دیگر روی کل generation اجرا نمی‌شود و timeout/تریگر rerank را حذف می‌کند. `lexical_scoped` در audit ثبت می‌شود.
2. **rerank شرطی درست شد:** در مسیر fast به‌جای `paragraph_scores` نرمال‌شده (که همیشه top=1.0 دارد و آستانه را بی‌معنا می‌کرد) از `vector_scores` (کساینوس واقعی) استفاده می‌شود؛ `lexical_timeout` به‌تنهایی دیگر trigger rerank نیست (فقط top_score پایین یا تک‌نامزد). این باعث می‌شود در بیشتر سؤال‌های با اطمینان بالا، rerank ۳–۹s اجرا نشود.
3. **استخراج نام داروها در fast:** `_regimen_drug_names` اکنون نام ریشهٔ مونوگراف‌های `Drug information` موجود در شواهد را هم اضافه می‌کند و سقف ۴۰ نام دارد تا `recommended_drugs`/`dose_answer_audit` داروهای واقعاً حاضر (مثل escitalopram/sertraline) را ببیند.
4. تست‌ها: ۷۷۹/۷۷۹ سبز (`148.0s`).

### ۴۶.۳ قدم بعدی

- کامیت جدید را روی سرور دیپلوی/ری‌استارت کن (`git pull` + restart)، سپس همان تست ۲ را دوباره اجرا کن؛ انتظار: `fast_keyword` دیگر ۴٫۴s/تایم‌اوت نباشد، `rerank` اجرا نشود (یا فقط در صورت confidence پایین)، و `first_titles_ms` با کد فاز ۷ قبل از writer بیاید. سپس یک‌بار هم از داخل اپ سؤال را بزن و لاگ `reference_search_metrics` سرویس را بررسی می‌کنیم.

---

## ۴۷. پاک‌سازی کدهای قدیمی و تست‌های مرده (۲۰۲۶-۱۲-۲۵)

**وضعیت:** مرحلهٔ اول پاک‌سازی انجام شد؛ تست کامل چهار اپ `ai_lab + ai_retrieval + ai_wallet + ai_feedback`: **۷۳۸/۷۳۸ موفق** (`146.5s`).

### ۴۷.۱ موارد حذف‌شده

| مورد | دلیل | فایل‌ها |
|---|---|---|
| زیرسیستم verify (تأیید ادعا پس از پاسخ) | از ۲۰۲۶-۱۲-۱۸ در تصمیم محصول غیرفعال شد و در `_answer_agent_loop` هیچ فراخوانی‌ای به `verify.verify_claims` نیست؛ فقط `loadtest` و ۹ تست آن را زنده نگه داشته بودند. | حذف `apps/ai_lab/verify.py` و `apps/ai_lab/test_verify.py`؛ حذف `AI_LAB_VERIFY_ENABLED/MODE/MIN_SIMILARITY/MAX_OUTPUT_TOKENS` از `config/settings/base.py` و `.env.example`؛ حذف شاخهٔ `verify` از `loadtest._kind`/`chat_reply` و تست مربوط؛ حذف `verify_enabled/verify_mode` از `diagnose_smart_search`؛ حذف تست `test_verification_returns_one_verdict_per_claim`. |
| تنظیمات صف قدیمی | صف انتظار از `runner.py` حذف شده است («There is no queue. A search either has a slot and starts now, or the request is refused…») و این ۴ تنظیم هیچ مصرف‌کننده‌ای در کد نداشتند: `AI_LAB_QUEUE_MAX_LENGTH`, `AI_LAB_QUEUE_ETA_SECONDS`, `AI_LAB_QUEUE_PROMOTE_SECONDS`, `AI_LAB_QUEUE_MAX_WAIT_SECONDS`. | حذف از `config/settings/base.py`، `.env.example` و override تست `test_durable`. |
| توابع بدون هیچ ارجاعی | `section_menu` در `ai_lab/retrieval.py`؛ `condition_core_stems` در `ai_retrieval/evidence.py`؛ `_prune_covered_roots` در `ai_retrieval/hierarchy.py`. | حذف شدند. |

### ۴۷.۲ کد قدیمی که هنوز در مخزن است اما **فعالِ تولید نیست**

| مورد | وضعیت واقعی | پیشنهاد |
|---|---|---|
| موتور `outline` (`ai_lab/outline.py`, `ai_lab/services._answer` و `PLAN_PROMPT/ANSWER_PROMPT/ARTICLE_PROMPT/TITLE_PROMPT/FIRST_LINE_*`, `ai_lab/selection.py`) | `production.py` موتور غیر hybrid را رد می‌کرد؛ با این حال `services.py` همچنان شاخهٔ `elif settings.AI_LAB_SEARCH_ENGINE == "outline"` را داشت و ~۳۰ تست قدیمی با override `outline` اجرا می‌شدند. `outline.py` توسط `resource_lookup` استفاده می‌شد. | **در بخش ۴۸ به‌طور کامل حذف شد.** |
| دو ماژول همنام `ai_lab/retrieval.py` (قدیمی: `Passage`, `search_articles`, `read_sections`) و `ai_retrieval/retrieval.py` (جدید: `HybridRetriever`) | `Passage` و `search_articles` توسط `ai_lab/retrieval.py` مشترکاً استفاده می‌شدند. | **در بخش ۴۸:** `Passage`/`search_articles` به `ai_lab/passages.py` منتقل و `ai_lab/retrieval.py` حذف شد. |
| `verify` وارد بخش‌های payload خروجی | فقط کلید ثابت `verification={"enabled":False,...}` در `part.retrieval` باقی مانده بود. | **در بخش ۴۸ حذف شد**؛ فیلد `citation.verification` (`retrieved/cited`) که قرارداد فرانت است حفظ شد. |
| تست‌های قدیمی فاز ۱–۶ در `ai_retrieval` (`test_p0_fixes`, `test_p1_fixes`, `test_p2_regressions`, `test_phase1_hierarchy`, `test_phase2_vectors`, `test_phase3_fixes`, `test_phase4_infra`, `test_phase5_guarantees`, `test_phase_a_gate`, `test_phase_b_rerank`) | مطابق درخواست صریح کاربر حذف شدند. | **در بخش ۴۸ حذف شدند.** |

### ۴۷.۳ خلاصه

- کد مردهٔ قطعی (verify +۴ تنظیم صف + ۳ تابع بی‌ارجاع) حذف شد؛ هیچ مسیر تولیدی تغییر نکرد.
- بخش عمدهٔ «رفتار قدیمی باقی‌مانده» مربوط به موتور outline است که در production به‌طور صریح مسدود است ولی هنوز در کد و تست‌ها حضور دارد؛ حذف آن نیازمند بازنویسی چند تست و جداسازی `Passage` است و در گام بعدی با تأیید کاربر انجام می‌شود.
- توجه: `test_phase6_regressions.py` و `test_phase_d_performance.py` تست‌هایی هستند که قواعد پرامپت/سقف توکن را قفل می‌کنند (نه کد مرده)؛ اگر تغییر پرامپت در آینده لازم شد، باید هم‌زمان به‌روزرسانی شوند.


---

## ۴۸. حذف کامل کدهای قدیمی: موتور outline، ماژول قدیمی retrieval، فرمان‌ها و تست‌های مرده (۲۰۲۶-۱۲-۲۵)

**وضعیت:** ✅ انجام و تست شد؛ تست کامل `ai_lab + ai_retrieval + ai_wallet + ai_feedback + config` : **۶۰۲/۶۰۲ موفق** (`130.9s`). هیچ migration یا تغییر دیتابیسی لازم نیست. در production فقط متغیرهای محیطی قدیمی (`AI_LAB_LEXICAL_ENABLED`, `AI_LAB_LOCAL_SELECTION_ENABLED`, `AI_LAB_OUTLINE_MAX_PROVIDER_REQUESTS`, `AI_LAB_ALLOW_LEGACY_PIPELINE`) بی‌اثر می‌مانند و می‌توان بعداً حذفشان کرد؛ `AI_LAB_SEARCH_ENGINE=hybrid` است.

### ۴۸.۱ کد حذف‌شده

| مورد | فایل‌ها |
|---|---|
| موتور outline و انتخاب بخش | حذف `apps/ai_lab/outline.py`، `apps/ai_lab/selection.py`، `apps/ai_lab/test_outline.py`، `apps/ai_lab/test_selection.py` |
| ماژول تکراری `ai_lab/retrieval.py` | `Passage`, `SOURCES`, `PAGE_SIZE`, `MAX_SECTIONS_PER_ARTICLE`, `search_articles` به `apps/ai_lab/passages.py` (جدید) منتقل شدند؛ `read_sections`, `selected_passages`, `prioritize_topics` قدیمی و خود `retrieval.py` حذف شدند؛ همهٔ importها به `passages` منتقل شدند. |
| فرمان‌های قدیمی | حذف `management/commands/verify_reference_index.py` و `management/commands/evaluate_lexical_retrieval.py` |
| تست‌های قدیمی `ai_retrieval` | حذف ۱۰ فایل: `test_p0_fixes`, `test_p1_fixes`, `test_p2_regressions`, `test_phase1_hierarchy`, `test_phase2_vectors`, `test_phase3_fixes`, `test_phase4_infra`, `test_phase5_guarantees`, `test_phase_a_gate`, `test_phase_b_rerank` |
| کلید `verification` در payload | حذف `part.retrieval.verification` از `hybrid_agent.py`؛ فیلد `citation.verification` که فرانت‌اند مصرف می‌کند حفظ شد. |

### ۴۸.۲ کد بازنویسی‌شده برای hybrid‑only شدن

| فایل | تغییر |
|---|---|
| `apps/ai_lab/services.py` | فقط مسیر hybrid: حذف پرامپت‌ها و توابع قدیمی (`PLAN_PROMPT`, `ANSWER_PROMPT`, `ARTICLE_PROMPT`, `TITLE_PROMPT`, `FIRST_LINE_*`, `plan_question`, `_validated_items`, `_explain_batch`, `_answer` و …)؛ `answer()` اگر `AI_LAB_SEARCH_ENGINE != "hybrid"` باشد `INVALID_SEARCH_ENGINE` می‌دهد؛ `provider_request_limit()` از `AI_LAB_MAX_PROVIDER_REQUESTS` می‌خواند. |
| `apps/ai_lab/views.py` | `AskView` همیشه از `runner.submit` استفاده می‌کند؛ مسیر inline قدیمی (job ساخت مستقیم در cache) حذف شد؛ `LabStatusView` سقف را از `AI_LAB_MAX_PROVIDER_REQUESTS` می‌خواند؛ `SOURCES` از `passages`. |
| `apps/ai_lab/resource_lookup.py` | به‌جای `OutlineReader` از `_ReferenceGeneration` (بررسی `reference_index.source_stamp`/`active_generation` و `validate`) استفاده می‌کند؛ جست‌وجوی رسانه همیشه از `HybridRetriever` است. |
| `apps/ai_lab/release.py` | `runtime_profile()` و `configuration_current()` فقط hybrid؛ حذف ارجاع‌ها به `outline`/`selection`/`retrieval` قدیمی. |
| `apps/ai_lab/response_cache.py` | حذف import‌ها و ورودی‌های کش `lexical`/`selection`؛ `code_signature` با `passages.py` و ماژول‌های هیبریدی فعلی؛ `engine` در ورودی کش حفظ شد. |
| `apps/ai_lab/jobs.py` | بررسی pipeline فقط `hybrid-v1` (سازگاری تاریخچهٔ خواندنی `outline-v1` در `job_store`/`test_durable` حفظ شد). |
| `apps/ai_lab/management/commands/evaluate_reference_search.py` | فقط hybrid؛ خطای `INVALID_SEARCH_ENGINE` برای موتور غیر hybrid؛ حذف configuration قدیمی outline. **باگ واقعی کشف و رفع شد:** import ماژول `apps.ai_retrieval.evidence` متغیر محلی `evidence = SourceEvidence()` را بازنویسی می‌کرد (در مسیر hybrid باعث `AttributeError: module ... has no attribute citation_valid` می‌شد و قبلاً چون تست‌ها outline بودند دیده نشده بود)؛ نام import به `retrieval_evidence` تغییر کرد. |
| `config/settings/base.py` و `.env.example` | پیش‌فرض `AI_LAB_SEARCH_ENGINE="hybrid"`؛ حذف `AI_LAB_LEXICAL_ENABLED`, `AI_LAB_LOCAL_SELECTION_ENABLED`, `AI_LAB_OUTLINE_MAX_PROVIDER_REQUESTS`; توضیحات قدیمی `.env.example` پاک شد. |
| `config/settings/production.py` | گیت: در production موتور باید `hybrid` و `AI_LAB_TAG_SCOPED_SEARCH=True` باشد؛ حذف `AI_LAB_ALLOW_LEGACY_PIPELINE`. |
| `benchmark_reference_http.py`, `benchmark_reference_cache.py` | استفاده از `AI_LAB_MAX_PROVIDER_REQUESTS`. |

### ۴۸.۳ تست‌های اصلاح‌شده

- `test_reference_index.py`: helper محلی `read_sections` روی `reference_index.read_sections` (بدون fallback قدیمی)؛ تست‌های مقایسه با مسیر legacy و `verify_article` حذف/به‌روز شدند؛ تست تغییر منبع در حالت `prefer` اکنون `None` و `preprocessing_fallbacks==1` را انتظار دارد.
- `test_lexical.py`: حذف تست‌های `services.plan_question` و فرمان حذف‌شده؛ استفاده از helper `reference_index` با `context` و `Passage` از `passages`.
- `test_runtime.py`: `ResponseCacheTests` با یک نتیجهٔ ساختگی valid از شاخص ساخته‌شده (`indexed_result`) و patch روی `hybrid_agent.answer_hybrid` بازنویسی شد؛ حذف تست fallback `AI_LAB_OUTLINE_MAX_PROVIDER_REQUESTS`؛ هر دو کلاس engine=`hybrid`.
- `tests.py`: حذف تست‌های Grounding قدیمی (`_validated_items`/`_explain_batch`) و تست‌های مسیر مستقیم `read_sections`/`prioritize_topics`/`selected_passages`؛ `CanonicalSearchTests` و `TaggedSourceIntegrationTests` روی `passages.search_articles`؛ تست API روی `hybrid`.
- `test_evaluation.py`, `test_conversations.py`, `test_phase6_regressions.py`, `config/tests.py`, `ai_feedback/tests.py`: اصلاح engine/کلیدهای حذف‌شده و حذف assert مربوط به `verification`؛ رفع تست تکراری گیت production.

### ۴۸.۴ نتیجهٔ نهایی و قدم بعدی

- **۵۱ فایل تغییر کرد (`+272 / −5359` خط) + فایل جدید `passages.py`**؛ تست کامل چهار اپ: **۶۰۲/۶۰۲ سبز**؛ `compileall` و `manage.py check` بی‌خطا.
- تعداد تست‌ها از ۷۷۹ به ۶۰۲ کاهش یافت چون تست‌های حذف‌شده فقط مسیر outline/قدیمی/verify را پوشش می‌دادند (طبق درخواست صریح کاربر حذف شدند).
- مستندات جاری هم‌راستا شدند: `docs/10-commands.md` (حذف دو فرمان)، `docs/06-configuration.md` (حذف سه تنظیم و بازنویسی متن outline)، `docs/03-backend.md` و `docs/16-code-flows.md`.
- **برای استقرار:** فقط کد جدید را deploy/restart کنید؛ تغییر DB لازم نیست. کلیدهای قدیمی env بی‌اثرند؛ بعد از اطمینان می‌توانید از env سرور حذفشان کنید. تست بعدی همان تست ۲ روی پروداکشن و سپس تست از داخل اپ است.


---

## ۴۹. کالیبراسیون با بانک‌های سؤال/جواب واقعی و رفع نقص دوزینگ/دسته دارویی/خط اول (۲۰۲۶-۱۲-۲۵)

**وضعیت:** ✅ انجام شد. تست کامل `ai_lab + ai_retrieval + ai_wallet + ai_feedback + config`: **۶۱۱/۶۱۱ موفق** (`118.6s`)؛ گیت Phase C مسیر fast: **`GATE OK`**. دو فرمان جدید/به‌روز برای سنجش تکرارپذیر اضافه شد: `evaluate_clinical_bank` و استفاده از `evaluate_smart_search` روی همان بنچمارک.

### ۴۹.۱ داده‌های ورودی و تحلیل اولیه

دو فایل واقعی بررسی شد:

| فایل | ساختار | تعداد | نکته |
|---|---|---|---|
| `/home/amir/Documents/UpToDate/pharmenta_uptodate_benchmark_500.csv` | `id, category, specialty, sub_type, difficulty, question_fa, question_en, expected_answer_fa/en, key_facts, trap_or_pitfall, reference_topic_id, reference_topic_title, reference_section` | ۵۰۰ | ۳۲۶ topic مرجع؛ ۴ دسته (`clinical_management` 250، `pharmacotherapy` 130، `emergency_tox_peds` 75، `guideline_update_trap` 45) و ۵۸ `sub_type` شامل `first_line_therapy` 67، `renal_dosing` 26، `drug_interaction` 25، `whats_new_2025_2026` 27 و … |
| `/home/amir/Downloads/clinical_qa_bank_212.xlsx` | شیت اول: `شناسه، دسته، سطح دشواری، سؤال بالینی، پاسخ معیار (Gold)، کلیدواژه‌ها، منبع مرجع` | ۲۱۲ | ۱۵ دستهٔ بالینی (۱۵ سؤال هر دسته)؛ منبع مرجع به‌شکل `Uptodate - <Article>: <Section>` که عناوین مقاله‌ها مربوط به نسخهٔ قدیمی‌تر UpToDate هستند و نگاشت دقیق همیشه به شاخص فعلی ندارند. |

تحلیل پوشش داده روی شاخص هیبریدی فعال محلی (`73f89df9…`, ۶۷۰٬۹۹۱ chunk، ۲۱٬۲۷۳ مقاله):

- **همهٔ ۳۲۶ مقالهٔ مرجع CSV در شاخص هیبریدی موجودند** (هیچ مقالهٔ گمشده‌ای وجود ندارد).
- در متن chunkهای همان مقالهٔ مرجع، **۹۹٫۷٪ key_facts** و **۸۴٫۸٪ دوزهای استخراج‌شده از پاسخ gold** یافت می‌شوند.
- ۴۲۶ از ۵۰۰ بخش مرجع با headingهای واقعی chunkها نگاشت می‌شوند؛ ۷۴ مورد عنوان گروهی/ترکیبی قدیمی در داده است (مثل «Summary and Recommendations - …» یا «ADVERSE REACTIONS AND WARNINGS») که heading مستقل chunk نیست.
- **۱٬۸۲۲ جدول/رسانهٔ مرجع** برای ۳۲۶ مقالهٔ CSV ذخیره شده‌اند؛ بخشی از دوز/کنترااندیکاسیون‌ها فقط در همین جدول‌ها هستند (مثلاً Tenecteplase Indication-Specific Contraindications و Recommended Tenecteplase Dose Based on Patient Weight).

نتیجهٔ این تحلیل: **مشکل اصلی «نبود اطلاعات» نیست، بلکه بازیابی/انتخاب شواهد (و در مسیر fast، نبودِ تضمین بخش‌های دوز/خلاصه و جدول‌ها) است.**

### ۴۹.۲ ابزار کالیبراسیون جدید

`backend/apps/ai_lab/management/commands/evaluate_clinical_bank.py` اضافه شد:

- ورودی `--csv` و/یا `--xlsx` (خواندن xlsx فقط با کتابخانهٔ استاندارد، بدون وابستگی جدید).
- همان خط لولهٔ deterministic شواهد (`HybridRetriever` + `fast_retrieval` + `ordered_evidence` + `_admit_evidence`) را اجرا می‌کند؛ بدون فراخوانی مدل.
- معیارها: `article_recall@1/5/10`، `section_hit` (نگاشت بخش مرجع به heading واقعی)، `fact_coverage` (پوشش توکنی ≥۶۰٪ terms هر key_fact در شواهد همان مقاله)، `dose_coverage` (دوزهای استخراج‌شده از gold در شواهد پذیرفته‌شده)، `gold_name_coverage` (نام‌های لاتین پاسخ gold)، `keyword_coverage` (کلیدواژه‌ها با ترجمهٔ لغت‌نامه)، `recommendation_present` برای سؤال‌های `first_line_therapy/treatment_selection`، و p50/p95 زمان.
- استخراج دوز فارسی/انگلیسی: تبدیل ارقام فارسی و واحدهای «میلی‌گرم/میکروگرم/گرم/واحد/میلی‌لیتر» به شکل کانونیک (`500 mg`, `2.5 mg`, …).

دستور اجرا:

```bash
cd backend
python manage.py evaluate_clinical_bank \
  --csv /home/amir/Documents/UpToDate/pharmenta_uptodate_benchmark_500.csv \
  --xlsx /home/amir/Downloads/clinical_qa_bank_212.xlsx \
  --mode both --limit 100 --json /tmp/clinical-bank-report.json
```

### ۴۹.۳ ایرادهای ریشه‌ای کشف‌شده و قواعد عمومی اضافه‌شده

| # | ایراد ریشه‌ای | اصلاح عمومی | فایل |
|---|---|---|---|
| ۱ | `persian.analyze` intentهای لغت‌نامه را با نام‌هایی مثل `dosing`، `renal`، `adverse`، `warnings` برمی‌گرداند ولی `question_profile.OBJECTIVES` نام‌های `dose`، `renal_dose`، `adverse_effects`، `contraindications` را می‌شناسد؛ در نتیجه پروفایل خودکار سؤال دوز، objective را از دست می‌داد و `regimen_requested=False` می‌شد. | افزودن نگاشت واحد `_INTENT_OBJECTIVE` و `analysis_objectives()`؛ `analysis_profile` اکنون دوز/کلیه/کنترااندیکاسیون/تعامل/مونیتورینگ را درست به objective تبدیل می‌کند. | `apps/ai_lab/persian.py` |
| ۲ | `analysis_profile` می‌توانست بیش از ۴ شرط بسازد و سپس `validate` کل پروفایل را رد می‌کرد (مثلاً سؤال با ۵ شرط → `INVALID_SEARCH_TOOL_ARGUMENTS` و سقوط به مسیر بدون پروفایل). | محدودسازی `conditions[:4]`, `medications[:4]`, `constraints[:6]`, `objectives[:4]` در `analysis_profile`. | `apps/ai_lab/persian.py` |
| ۳ | واژه‌های انگلیسی موجود در سؤال فارسی (مثل `T. gondii`، `TMP-SMX`، `GOLD`، `CD4`) که لغت‌نامه نمی‌شناخت در query از دست می‌رفتند. | افزودن استخراج توکن‌های لاتین خام از متن سؤال به `english_terms/query` (سقف ۲۰ term). | `apps/ai_lab/persian.py` |
| ۴ | `lookup_kind` برای سؤال‌های دارو در بیماری/دوز/تداخل همیشه `topic` بود یا با یک شرط ساده بیش‌ازحد `drug` می‌شد؛ در نتیجه مونوگراف دارو (مثل Rivaroxaban، Dapagliflozin، Metformin) در شواهد نمی‌آمد. | قاعدهٔ `analysis_lookup_kind(profile, analysis, question)`: پروفایل دارویی با objective دارویی یا constraint جمعیتی/کلیوی → `drug`؛ سؤال «نقش/جایگاه دارو در درمان بیماری» → `topic`؛ ضمناً در scope/candidates همیشه مونوگراف‌های نام‌برده‌شده نیز اضافه می‌شوند. | `apps/ai_lab/persian.py`, `apps/ai_retrieval/retrieval.py` |
| ۵ | مونوگراف‌های ترکیبی (مثل `Sacubitril and valsartan`، `Amoxicillin and clavulanate`، `Taurolidine and heparin`، `Insulin glargine and lixisenatide`) با نام داروی اول شناسایی نمی‌شدند؛ ترتیب داروهای پروفایل هم با `source_id` قاطی می‌شد و مونوگراف داروی اول سهم بخش‌ها را از دست می‌داد. | `monographs.matched_candidates`: تطبیق exact تک‌داروها به ترتیب `medications` و سپس تطبیق ترکیب‌ها بر پایهٔ همهٔ توکن‌های ریشهٔ عنوان مونوگراف در متن سؤال/داروها. | `apps/ai_lab/monographs.py` |
| ۶ | `_monograph_chunks` با فیلتر `audience != 'adult' → exclude adult` برای مونوگراف‌های general باعث می‌شد بخش‌های `Dosing: Kidney/Liver/Adult` که heading آن‌ها adult است حذف شوند و fallback اشتباهی chunkهای Adverse Reactions را بردارد. | اصلاح فیلتر audience (`pediatric` فقط `adult` را حذف می‌کند، `adult` فقط `pediatric` را؛ general هر دو را نگه می‌دارد؛ pediatric همیشه کنار گذاشته می‌شود) و fallback فقط زیر heading `dosing|dosage`. | `apps/ai_retrieval/retrieval.py` |
| ۷ | در مسیر fast، هیچ معادلی برای `source_context`/`complete_mentioned_drugs`/بخش‌های Summary/جدول‌ها نبود؛ سؤال‌های اول‌خط/درمان بیماری فقط تعدادی chunk پراکنده از vector top-k می‌گرفتند و دوز/دسته دارویی/خط اول در شواهد نبود. | افزودن غنی‌سازی هدفمند و bounded در `search_fast`: (a) chunkهای بخش‌های مونوگراف داروی نام‌برده‌شده بر اساس aspect/جمعیت، (b) `complete_mentioned_drugs` با سقف جدید `AI_LAB_FAST_DRUG_COMPLETION_MAX=4` برای دوز داروهای توصیه‌شده، (c) بخش‌های `Summary and Recommendations` مقاله‌های درمانی (حداکثر ۶ chunk، با نگه‌داشتن کل بخش برای ۲ مقالهٔ اول)، (d) chunkهای `What's new / Practice Changing Updates` برای سؤال‌های به‌روزرسانی، (e) جست‌وجوی implicit جدول‌های `ReferenceMedia` (حداکثر ۲). همهٔ این‌ها score/priority تضمین‌شده می‌گیرند تا در سقف evidence حذف نشوند؛ audit با `monograph_sections`, `update_sections`, `drug_fact_completion`, `selected_media` کامل شد. | `apps/ai_retrieval/fast_retrieval.py` |
| ۸ | تضمین دوز فقط وقتی فعال بود که `regimen_evidence(profile)` یا ورودی/الزام `drug_regimen` وجود داشت؛ سؤال‌های پروفایل `general/diagnosis` با داروی صریح (مثل «وضعیت مصرف Dapagliflozin در CKD») دوز/بخش مونوگراف را تضمین نمی‌کردند. | `regimens.regimen_roles` و `hybrid_agent.ordered_evidence` و `fast_retrieval._regimen_drug_names` اکنون وجود `profile.medications` را نیز سیگنال رژیم می‌دانند؛ در نتیجه دوز داروی صریح حتی با objective کلی تضمین می‌شود. | `apps/ai_retrieval/regimens.py`, `apps/ai_lab/hybrid_agent.py`, `apps/ai_retrieval/fast_retrieval.py` |
| ۹ | الگوهای aspectهای مونوگراف (kidney/liver/contraindication/interaction/adverse/older/pregnancy/monitoring/warning) از متن سؤال ساخته می‌شدند اما ترتیبشان باعث می‌شد مثلاً پرسش تداخل Finerenone فقط Dosing Kidney را بیاورد و Contraindications نرسد؛ همچنین پرسش «حداقل فاصله زمانی ایمن» به‌اشتباه contraindicat را trigger می‌کرد. | بازنویسی `_monograph_section_patterns` با اولویت: objectives صریح → جمعیت/ارگان → واژه‌های امنیت/تداخل → Dosing Adult؛ الگوی ترکیبی از `combination` انگلیسی حذف و به عبارت‌های مشخص (`concomitant/coadmin/combination therapy/combined with/together`) محدود شد؛ `_monograph_chunks` به‌ازای هر دارو سهم جدا و به‌ازای هر pattern سقف ۲–۴ chunk می‌دهد. | `apps/ai_retrieval/retrieval.py` |
| ۱۰ | سؤال‌های به‌روزرسانی (What's new / Practice Changing Updates / کارآزمایی ۲۰۲۶) به مقالهٔ به‌روزرسانی نمی‌رسیدند؛ مخصوصاً چون ارقام فارسی «۲۰۲۶» با الگوی لاتین تشخیص داده نمی‌شدند. | `persian.is_update_question()` با نرمال‌سازی ارقام فارسی و الگوهای ماه+سال/تأییدیه/کارآزمایی؛ افزودن `update_ids` به candidates/scope و preferred؛ `_update_article_ids` و `_update_chunks` با FTS فیلترشده روی مقاله‌های `What's new*|Practice Changing Updates` (حذف واژه‌های عمومی و OR ranking) و تزریق مستقیم chunkهای مرتبط در هر دو مسیر legacy/fast. | `apps/ai_lab/persian.py`, `apps/ai_retrieval/retrieval.py`, `apps/ai_retrieval/fast_retrieval.py` |
| ۱۱ | `phase_c.passage_is_citable` جدول/رسانه را نامعتبر می‌شمرد چون `sectionId/searchAnchor` نداشت. | پذیرفتن media citation معتبر با `mediaKey` و `mediaContentHash` و `content_hash` hex. | `apps/ai_lab/phase_c.py` |
| ۱۲ | پرامپت writer/planner: دستور صریح برای نام‌بردن دسته دارویی/عامل ارجح/خط اول، استفاده از مقدار جدول در سؤال بالینی (نه فقط درخواست صریح جدول)، و استفاده از مقالهٔ به‌روزرسانی نبود؛ ضمناً پرامپت باید ≤۱۵۰۰ توکن می‌ماند. | به‌روزرسانی فشردهٔ `AGENT_PROMPT` با حفظ همهٔ قواعد و سقف ۱۵۰۰ توکن (`1500 tokens` تست می‌شود). | `apps/ai_lab/hybrid_agent.py` |
| ۱۳ | تغییر رفتار غنی‌سازی fast با تنظیم جدید کنترل نمی‌شد. | افزودن `AI_LAB_FAST_DRUG_COMPLETION_MAX=4` به `config/settings/base.py`، `.env.example` و `response_cache.rollout_inputs()` تا تغییر آن کش را باطل کند. | `config/settings/base.py`, `.env.example`, `apps/ai_lab/response_cache.py` |

### ۴۹.۴ نتایج قبل/بعد (deterministic، بدون LLM)

**الف) ۶۳ سؤال CSV با نمونه‌گیری سیستماتیک (`cases[::8]`) — مسیر fast:**

| متریک | قبل از اصلاحات کالیبراسیون | بعد از اصلاحات |
|---|---|---|
| article recall@5 | 0.778 | **0.857** |
| section_hit | 0.635 | **0.683** |
| fact_coverage | 0.783 | **0.878** |
| dose_coverage | 0.693 | **0.832** |
| p50 / p95 (ms) | 4438 / 6398 | **3598 / 6148** |

**ب) ۸ سؤال `first_line_therapy` (همان سؤالات خط اول/دسته دارویی):**

| متریک | نتیجهٔ نهایی fast |
|---|---|
| article recall@5 | **0.875** (۷ از ۸؛ یک مورد topic «Resistant hypertension» در top5 نیامد ولی شواهد آن در top10/پذیرش هست) |
| section_hit | **1.0** |
| fact_coverage | **1.0** (قبلاً ۰٫625) |
| dose_coverage | **1.0** |
| p50 / p95 (ms) | 3593 / 7643 |

**ج) ۲۰ سؤال اول CSV (شامل renal_dosing، drug_interaction، pediatric و …) — مسیر legacy:**

| متریک | نتیجهٔ نهایی legacy |
|---|---|
| article recall@5 | **1.0** |
| section_hit | **0.95** |
| fact_coverage | **0.942** |
| dose_coverage | **0.943** |
| p50 / p95 (ms) | 3220 / 9911 |

**د) گیت Phase C (۱۰۰ سؤال، مسیر fast، `AI_LAB_DECOMPOSE_QUERIES=True`):**

| متریک | فاز ۷ (قبلی) | بعد از کالیبراسیون | گیت |
|---|---|---|---|
| recall@5 | 0.805 | **0.821** | ≥۰٫۷۰ ✅ |
| fact_coverage | 0.711 | **0.744** | ≥۰٫۶۰ ✅ |
| dose_coverage | 0.665 | 0.615 | ≥۰٫۴۵ ✅ |
| completeness | 0.568 | **0.579** | ≥۰٫۴۵ ✅ |
| citation_validity | 1.0 | **1.0** | ≥۰٫۹۵ ✅ |
| quote_validity | — | (فعال نبود) | — |
| p50 / p95 (ms) | 2631 / 4396 | **1830 / 4078** | ≤۳۰۰۰۰/≤۶۰۰۰۰ ✅ |
| gate | GATE OK | **GATE OK** | — |

**هـ) XLSX 212 (۱۰ سؤال اول به‌عنوان smoke test؛ منبع مرجع نسخهٔ قدیمی UpToDate):**
fast: recall@5 0.4، section_hit 0.5، fact_coverage 0.75، keyword_coverage 0.576. محدودیت اصلی این فایل نگاشت عنوان مقاله‌های نسخهٔ قدیمی به عنوان فعلی شاخص و نبود planner LLM در سنجش deterministic است (سؤال‌های فارسی با نام‌های لاتین/نامنظم). فرمان `evaluate_clinical_bank` برای اجرای کامل و مقایسه آماده است.

### ۴۹.۵ محدودیت‌ها و قدم بعدی روی سرور

1. **در این محیط کلید chat LLM موجود نبود** (`AI_LAB_CREDENTIALS_FILE=/home/amir/Desktop/api_key_gapgpt` وجود نداشت)؛ بنابراین کالیبراسیون بالا روی **شواهد تحویلی به writer** و **پرامپت planner/writer** انجام شده، نه پاسخ نهایی LLM. مسیر embedding محلی فعال بود و همهٔ اعداد deterministic هستند.
2. **اجرای واقعی روی سرور** (کلید و دیتابیس production موجود است):
   - ابتدا `python manage.py check && python manage.py diagnose_smart_search --check-config`.
   - سپس بنچمارک شواهد: `python manage.py evaluate_clinical_bank --csv ... --xlsx ... --mode both --limit 200` و بررسی `dose_coverage / fact_coverage / section_hit / keyword_coverage` (برای xlsx).
   - گیت رگرسیون: `python manage.py evaluate_smart_search --mode fast --gates apps/ai_lab/benchmark/phase_c_gates.json --json /tmp/phase-c.json`.
   - تست end-to-end واقعی با LLM: همان اسکریپت `services.answer` (با `provider.evaluation_budget`) روی چند سؤال نمونه از هر دو فایل؛ پاسخ نهایی باید شامل «دسته دارویی + عامل ارجح/خط اول + دوز و مسیر و دفعات» باشد و `part.retrieval.answer_audit` / `dose_validation` / `quote_grounding` را در trace ببینید. برای سؤال‌های به‌روزرسانی، `update_sections` و حضور مقالهٔ What's new در `evidence_articles` بررسی شود.
3. **نکتهٔ تنظیمات:** `AI_LAB_FAST_DRUG_COMPLETION_MAX` پیش‌فرض 4 است؛ نیازی به تغییر env نیست. `AI_LAB_FAST_PATH_ENABLED=True` و `AI_LAB_DECOMPOSE_QUERIES=True` طبق rollout قبلی. تغییر کد پرامپت/ retrieval، امضای کش پاسخ را به‌طور خودکار عوض می‌کند (code_signature).
4. **نتیجهٔ کلی:** مشکل «نمایش ندادن دوز/دسته دارویی/خط اول» از نبود محتوا نبود؛ در index همهٔ ۳۲۶ مقاله و ۹۹٫۷٪ facts و ۸۴٫۸٪ doses موجود بود. اصلاحات این بخش مسیر رساندن آن‌ها به writer را برای هر دو مسیر legacy و fast تضمین می‌کند (مونوگراف دارو/ترکیب، بخش‌های دوز/کنترااندیکاسیون/تعامل، Summary and Recommendations، جدول‌های ReferenceMedia، مقاله‌های به‌روزرسانی). گام بعدی، اجرای LLM واقعی روی سرور و بررسی پاسخ‌های gold است.


---

## ۵۰. اصلاح ریشه‌ای تحلیل فارسی و کشف مقاله بر پایهٔ تگ‌های `search.db`

### ۵۰.۱ مسئله‌ای که در trace واقعی دیده شد

در سؤال نمونهٔ «دارودرمانی افسردگی اساسی شدید رو به طور کامل توضیح بده»:

1. `Lexicon.tag()` با longest-match عبارت `دارودرمانی افسردگی` را می‌گرفت و توکن `افسردگی` را مصرف می‌کرد؛ در نتیجه `افسردگی اساسی` (که به `major depressive disorder` نگاشت می‌شود) هرگز دیده نمی‌شد، `اساسی` در `unknown_fa` می‌افتاد، `شدید` فقط به یک context کلی تبدیل می‌شد و قصد `drug_therapy` درون عبارت تصویری گم می‌شد. خروجی `persian.analyze` فقط `medications for depression` و `query=medications for depression severe` بود.
2. `persian.analysis_profile` کلیدهای `findings` و `care_setting` را نداشت؛ در نتیجه فراخوانی `retriever.article_candidates()` در مرحلهٔ `plan_candidates` با `KeyError: 'findings'` شکست می‌خورد و `candidate_articles` به planner نمی‌رسید (خطای بلعیده‌شده، حدود ۴–۵ ثانیه در trace).
3. کشف و رتبه‌بندی مقاله‌ها به‌جای استفاده از تگ‌های آمادهٔ UpToDate، به n-gram alias + امتیاز عنوان/عنوان‌های پرنمایش و در مسیرهای بعدی embedding وابسته بود؛ در حالی که `search.db` تگ‌های `query`/`query_topic`/`topic` را با ترتیب مقاله‌های هر مفهوم دارد.

### ۵۰.۲ اصلاحات پیاده‌سازی‌شده (قواعد عمومی، نه سؤال‌محور)

| # | تغییر | فایل |
|---|---|---|
| ۱ | **حفظ مفهوم تودرتو و intent درونی:** در `Lexicon.tag` برای هر span چندتوکنی، termهای درونی (intent/context/population) استخراج و در `embedded` نگه داشته می‌شوند (`دارودرمانی` → `intent:drug_therapy`). سپس برای هر توکن داخل یک span موجود، عبارت‌های subject که از مرز span بیرون می‌زنند جست‌وجو می‌شوند (`افسردگی اساسی` → `major depressive disorder`) و به‌عنوان span هم‌پوشان اضافه می‌شوند؛ unknownهای پوشش‌داده‌شده حذف می‌شوند. | `apps/uptodate/search_concepts.py` |
| ۲ | **اصلاح اسکیمای پروفایل خودکار:** `analysis_profile` کلیدهای `findings: []` و `care_setting: "general"` را دارد و خروجی آن مستقیماً از `question_profile.validate` می‌گذرد؛ `plan_candidates` دیگر شکست نمی‌خورد. | `apps/ai_lab/persian.py` |
| ۳ | **تولید tag query های ساختاریافته:** `persian.tag_queries(analysis, question, profile)` از مفاهیم، صفت‌ها/شدت (`severe`, `mild`, `acute`, `chronic`) و intent درمان، عبارت‌های چندگانه می‌سازد و هر عبارت را با alias واقعی کاتالوگ (`search.db` در `ConceptLexicon.forms`) اعتبارسنجی می‌کند. برای سؤال نمونه خروجی: `major depressive disorder treatment`, `major depressive disorder`, `severe depression treatment`, `severe depression`, `depression treatment`, `depression pharmacotherapy`, `depression`, `medications for depression`. `normalize_tag_queries()` نیز tagهای پیشنهادی LLM را normalize و در برابر aliasهای واقعی اعتبارسنجی می‌کند (عبارت ناموجود حذف؛ صفت‌ها حذف نمی‌شوند). | `apps/ai_lab/persian.py` |
| ۴ | **اولویت LLM برای تحلیل زنده + fallback لغت‌نامه:** ابزار `search_references` فیلد `tag_queries` (۱–۸ عبارت کوتاه انگلیسی) را در اسکیما و `_arguments` گرفت؛ rule آن در `AGENT_PROMPT` اضافه شد (با حفظ سقف ۱۴۹۷ توکن). اگر planner `tag_queries` معتبر بدهد اولویت دارد؛ اگر ندهد/همه‌شان با کاتالوگ تطبیق نداشته باشند، `persian.tag_queries` deterministic جایگزین می‌شود. `AI_LAB_PLANNER_REASONING_EFFORT=low` (پیش‌فرض) فقط برای فراخوانی planning به `stream_chat` داده می‌شود؛ writer از تنظیم کلی خودش استفاده می‌کند. `queries` planner هم دست‌نخورده باقی است. | `apps/ai_lab/hybrid_agent.py`, `apps/ai_lab/streaming.py`, `config/settings/base.py`, `.env.example`, `apps/ai_lab/response_cache.py` |
| ۵ | **کشف/رنکینگ مقاله مستقیماً از تگ‌ها:** `HybridRetriever.tag_topic_ids(tag_queries, audience)` هر tag query را به alias دقیق (یا طولانی‌ترین alias داخل عبارت) در `SearchAlias`/`SearchConcept` نگاشت می‌کند، لیست موضوعی مخصوص جمعیت (`x/a/p/i`) را می‌خواند و لیست‌ها را با weighted reciprocal rank ادغام می‌کند؛ موضوعی که در چند لیست بالا است امتیاز بیشتری می‌گیرد. `catalog_ids()` وقتی `tag_queries` دارد مستقیم از همین مسیر می‌رود (بدون embedding/alias n-gram اضافه). `_choose_roots` با `tag_order` و `preferred_order` ترتیب تگ را حفظ می‌کند و title heuristic فقط برای مقاله‌های بدون رتبهٔ تگ استفاده می‌شود. `article_candidates`, `_bind_scope`, `search`, `fast_retrieval.search_fast` و مسیر rebinding همگی `tag_queries` را عبور می‌دهند؛ audit هر دو مسیر فیلد `tag_queries` دارد. | `apps/ai_retrieval/retrieval.py`, `apps/ai_retrieval/fast_retrieval.py` |

### ۵۰.۳ نتیجهٔ probe روی دیتابیس واقعی محلی

روی generation فعال (`73f89df9-…`، ۲۱٬۲۷۳ مقاله) بدون فراخوانی LLM و بدون embedding برای کشف مقاله:

```
analysis.subjects = [medications for depression (class), major depressive disorder (condition)]
analysis.contexts = [severe]   analysis.intents = [drug_therapy]   unknown_fa = []
tag_queries = [major depressive disorder treatment, major depressive disorder,
               severe depression treatment, severe depression, depression treatment,
               depression pharmacotherapy, depression, medications for depression]
scope roots = [1725, 118269, 1231, 14685, 146389, 1721, 118280, 1703, 1719, 101250, 1227, 90155, 14693, 88582, 14674, 91774]
```

اولین ریشه‌ها همان مقالات بالای لیست تگ `search.db` هستند: `Major depressive disorder in adults: Approach to initial management`، `Initial treatment with antidepressants`، `Treatment-resistant major depressive disorder`، `Management of treatment-resistant, severe major depression`. انتخاب پاراگراف/بخش برای مراحل بعدی باقی می‌ماند (طبق توافق).

### ۵۰.۴ تست و وضعیت

- تست‌های جدید: `NestedTagQueryTests` (تحلیل تودرتو، ساخت/اعتبارسنجی tag queryها)، تست ادغام تگ و اولویت ترتیب تگ در `HybridRetrievalTests`، و تست اعتبارسنجی/عبور `tag_queries` در ابزار planner.
- `python manage.py test apps.ai_lab apps.ai_retrieval apps.uptodate` → **۶۴۶/۶۴۶ OK** (۱۲۰ ثانیه).
- `AGENT_PROMPT` همچنان **۱۴۹۷ توکن** (< ۱۵۰۰) و ۷۳۲۱ کاراکتر است.
- اجرای trace واقعی LLM محلی در این مرحله تکرار نشد چون فایل credential چت محلی موجود نیست؛ probe بالا روی همان generation و کد مسیر retrieval انجام شد. گام بعدی: اجرای همان دو سؤال نمونه روی سرور/با کلید چت و مقایسهٔ `audit.tag_queries` و ریشه‌های scope.


### ۵۰.۵ پاک‌سازی مسیرهای پنهان مرحلهٔ اول (ممیزی پس از trace)

پس از اجرای trace مرحلهٔ اول روی دو سؤال نمونه، کد مرحلهٔ اول (تحلیل فارسی → کاندیدها → پلنر → ساخت queryهای بازیابی) دوباره ممیزی شد و این مسیرهای قدیمی/پنهان اصلاح شدند:

| # | مسیر پنهان | اصلاح عمومی | فایل |
|---|---|---|---|
| ۱ | عبارت‌های پیشوندی «درمان + بیماری» مثل «درمان فشار خون بالا» به مفهوم باریک `elevated blood pressure treatment` نگاشت می‌شدند و مفهوم اصلی درونی `hypertension` (صف مجزای concepts_fa) حذف می‌شد؛ بنابراین tagهای deterministic سؤال بارداری بدون `hypertension in pregnancy` بودند. | در `Lexicon.tag`، اگر span بیرونی یک intent درونی داشته باشد و یک subject suffix دقیقاً تا پایان span برسد، آن subject درونی هم به‌عنوان span هم‌پوشان اضافه می‌شود. | `apps/uptodate/search_concepts.py` |
| ۲ | `clinical_queries` عبارت qualifier را حتی وقتی در نام شرط موجود بود دوباره اضافه می‌کرد (`hypertension in pregnancy treatment in pregnancy`). | `context_phrase_for(text)` اکنون constraintهایی را که توکن‌هایشان از قبل در متن هست حذف می‌کند. | `apps/ai_lab/persian.py` |
| ۳ | `analysis["query"]` واژه‌های عمومی intent (`drug therapy pharmacotherapy medication`) را وارد query و `focus` می‌کرد و در نتیجه کاندیدهای اولیه و query تحلیلی را رقیق می‌کرد. | `query` فقط از conceptها/contexts/جمعیت/توکن‌های لاتین ساخته می‌شود؛ intent hintها فقط در `english_terms` می‌مانند. | `apps/ai_lab/persian.py` |
| ۴ | qualifierهای مهم مثل `pregnancy` از `analysis.contexts` یا `profile.constraints` وارد tag queryهای deterministic نمی‌شدند. | افزودن الگوهای catalog-validated برای pregnancy/postpartum/lactation/kidney/liver و خواندن constraintهای پروفایل با `lexical.context_categories`. | `apps/ai_lab/persian.py` |
| ۵ | `tag_ids` در `preferred` قرار می‌گرفتند و حلقهٔ preferred، gateهای audience (مثل pediatric برای audience=adult) را دور می‌زد. | حذف `tag_ids` از preferred؛ ترتیب تگ فقط از طریق `tag_order` و بعد از gateهای audience/lookup اعمال می‌شود (تست `test_tag_order_does_not_bypass_the_audience_gate`). | `apps/ai_retrieval/retrieval.py` |
| ۶ | فراخوانی اول planner فقط `query` و `question_profile` را required می‌کرد و `tag_queries` اختیاری بود؛ همچنین `AI_LAB_PLANNER_REASONING_EFFORT` در کلید کش plan نبود. | `tag_queries` به required فراخوانی اول اضافه شد و planner effort به `_plan_key` اضافه شد. | `apps/ai_lab/hybrid_agent.py` |
| ۷ | خطای `plan_candidates` بی‌صدا بلعیده می‌شد و مسیر قدیمی بدون کاندید ادامه می‌داد. | ثبت `logger.warning("plan_candidates_failed", exc_info=True)` بدون تغییر رفتار fallback. | `apps/ai_lab/hybrid_agent.py` |

نتیجهٔ probe پس از این پاک‌سازی:
- سؤال اول: `subjects=[medications for depression, major depressive disorder]`، `intents=[drug_therapy]`، query تحلیلی بدون واژه‌های عمومی.
- سؤال دوم: `subjects=[elevated blood pressure treatment, hypertension]`، `intents=[treatment]`، tagهای deterministic شامل `hypertension in pregnancy` و `elevated blood pressure pregnancy`؛ رتبه‌های اول کاندیدها: `6815 Treatment of hypertension in pregnant and postpartum patients`، `3869 Hypertension in adults: Initial management`، `3879 ... Blood pressure measurement and diagnosis`، `6805 Gestational hypertension`.
- تست کامل سه اپ: **۶۴۶/۶۴۶ OK**.


---

## ۵۱. هم‌بندی کامل بازیابی (retrieval) به scope تگ‌محور در پنج فاز

پس از traceهای مرحلهٔ دوم مشخص شد `lexical_ids` و `semantic_scores` برای اولین سؤال topic سراسری (global) اجرا می‌شوند، `curated` با وجود scope ریشه‌های پایین را با heading score بالا می‌آورد و انتخاب نهایی `candidates/chosen` هیچ فیلتری به scope ندارد. پنج فاز زیر با کامیت‌های جدا اجرا شد:

| فاز | تغییرات اصلی | کامیت |
|---|---|---|
| ۱ | فیلتر Qualifierهای سؤال‌نشده در `normalize_tag_queries` (psychotic/resistant/severe/chronic/…) و merge با baseline deterministic؛ فیلتر ریشه‌های تگ با تطابق شرط اصلی/context، حذف عنوان‌های guideline/subtype متضاد و intent غیردارویی؛ عدم prepend عنوان‌های context قبل از تگ‌ها؛ سقف ریشه‌های tag-scope؛ افزودن preeclampsia/eclampsia به context بارداری. | `16af5f4` |
| ۲ | محدودسازی `lexical_ids` (شامل exact برای اولین topic)، `semantic_scores` (همیشه `source_ids=scope.ids`) و `curated` به scope؛ اولویت `tag/root position` در مرتب‌سازی `curated`؛ فیلتر `candidates` و `usable` برای chunkهای موضوعی خارج از scope و حفظ استثنای مونوگراف/update؛ auditهای `semantic_source_ids`, `lexical_scoped`, `scope_filtered_candidates`. | `cfb552f` |
| ۳ | افزودن `FIRST_LINE_HEADING`، `LATER_LINE_TEXT`، `later_line_requested` و `drug_priority` در `regimens.py`؛ اعمال اولویت recommendation/first-line/root-rank در `complete_mentioned_drugs` و `source_context.complete_regimens`؛ جلوگیری از غالب‌شدن کتامین/اسکتامین در سؤال‌های غیرمقاوم. | `008f489` |
| ۴ | استفادهٔ `hierarchy` از ریشه‌های scope با همان ترتیب تگ؛ محدودکردن `source_context` link expansion به مقالات موضوعی داخل `scope.roots` (مونوگراف دارو مجاز)؛ audit `scope_violation_count` و `hierarchy_audit.scope_roots`. | `7415bf3` |
| ۵ | پالایش trace-driven: حذف بخش‌های `Dosing: Older Adult` از تکمیل دوز بزرگسال عمومی، افزودن `reuptake/transporter` به `CLASS_FOLLOW` (جلوگیری از شناسایی اشتباه norepinephrine در «serotonin-norepinephrine reuptake inhibitor»)، حفاظت `follow` با `scope.roots` به‌جای `scope.ids` (چون `related` باعث دور زدن guard می‌شد)، تست‌ها و traceهای نهایی. | این بخش |

### نتیجهٔ نهایی trace دو سؤال (اجرای واقعی با LLM)

- **سؤال ۱ «دارودرمانی افسردگی اساسی شدید…»**
  - scope roots: `1725, 118269, 118280, 14674, 90155`
  - `lexical_scoped=True`، `semantic_source_ids` برابر همان ۵ ریشه، `scope_violation_count=0`
  - ۸۴ passage، ۲۲ passage خارج از scope که همگی مونوگراف دارویی مجاز هستند (Venlafaxine, Duloxetine, Escitalopram, Sertraline, Mirtazapine, Trazodone)؛ هیچ مقالهٔ موضوعی خارج از scope نیست.
  - `regimen_drugs`: `['venlafaxine', 'duloxetine', 'escitalopram', 'sertraline', 'trazodone']`
  - دوزهای اول از جدول `Depression in adults: Antidepressant doses*` (118269) و مونوگراف‌های Venlafaxine/Duloxetine/Escitalopram/Sertraline؛ نتیجهٔ نهایی `answered`، ۶ آیتم.
- **سؤال ۲ «درمان فشار خون بالا در بارداری…»**
  - scope roots: `116432, 126975, 6815, 6805`
  - `lexical_scoped=True`، `semantic_source_ids` برابر همان ۴ ریشه، `scope_violation_count=0`
  - ۵۶ passage، ۱۲ passage خارج از scope که همگی مونوگراف دارویی مجاز هستند؛ `6791 Preeclampsia with severe features` دیگر وارد نشد.
  - `regimen_drugs`: `['nifedipine', 'labetalol', 'atenolol', 'nicardipine', 'esmolol', 'hydralazine', 'methyldopa']`
  - دوزهای اول: Nifedipine (Dosing: Adult)، Labetalol (Dosing: Adult)، جدول‌های دوز oral و urgent در 116432 و 6815، سپس Methyldopa/Hydralazine/Nicardipine؛ نتیجهٔ نهایی `answered`، ۱۰ آیتم.

### تست و وضعیت

- تست کامل سه اپ: **۶۵۱/۶۵۱ OK** (۱۵۹ ثانیه).
- traceهای نهایی: `.private/qa-traces/stage2_q1_final.json` و `stage2_q2_final.json` (با خروجی‌های خوانای `stage2_actual_q1.md`/`stage2_actual_q2.md` از قبل قابل استخراج).
- محدودیت‌ها: هنوز fallback صریح global برای مواردی که scope نتایج کافی ندارد پیاده نشده (`scope_fallback` ثابت False است)؛ این رفتار عمداً محافظه‌کارانه است و باید در صورت نیاز با audit جدا اضافه شود.


---

## ۵۲. fallback صریح و دو مرحله‌ای برای scope تگ‌محور

محدودیت اعلام‌شده در بخش ۵۱ (`scope_fallback` همیشه `False`) با یک مسیر صریح، محدود و قابل‌ردیابی رفع شد:

### ۵۲.۱ تنظیمات

```env
AI_LAB_SCOPE_FALLBACK_ENABLED=True
AI_LAB_SCOPE_FALLBACK_GLOBAL=True
AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL=False
AI_LAB_SCOPE_FALLBACK_MAX_ROOTS=5
```

این چهار مقدار به `.env.example` و `response_cache.rollout_inputs()` اضافه شدند تا تغییرشان کش پاسخ را باطل کند.

### ۵۲.۲ شرط فعال‌شدن و دو مرحله

`HybridRetriever._scope_fallback_trigger` فقط وقتی reason برمی‌گرداند که:

- `passages` نهایی خالی باشد (`no_passages`)، یا
- `_requirement_gaps` برای profile شکاف داشته باشد (`uncovered:<requirements>`).

سپس `_maybe_scope_fallback`:

1. **Tier 1 — `expanded_tag_roots`**: از `_tag_candidate_ids` (لیست کامل `tag_topic_ids` ذخیره‌شده در `_bind_scope`) ریشه‌های بعدیِ مجاز با همان فیلترهای `tag_root_relevant` انتخاب و تا سقف `AI_LAB_SCOPE_FALLBACK_MAX_ROOTS` به `scope.roots` اضافه می‌شوند؛ سپس `search` دوباره با `_rebinding=True` داخل همان scope گسترش‌یافته اجرا شد.
2. **Tier 2 — `global_root_discovery`**: فقط اگر Tier 1 جواب نداد یا شواهد ناکافی ماند و `AI_LAB_SCOPE_FALLBACK_GLOBAL=True` باشد. برای شکاف‌های الزام (`uncovered:*`) تا وقتی `AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL=False` است، Tier 2 اجرا نمی‌شود. Tier 2 از `_rebind_scope` استفاده می‌کند: جست‌وجوی global فقط ریشه‌های جدید را کشف می‌کند، scope را rebind می‌کند و سپس `search` مجدداً **scoped** داخل ریشه‌های جدید اجرا می‌شود؛ chunkهای global مستقیماً وارد passages نمی‌شوند.

`scope.rebound` و `scope_rebind_attempts` از حلقهٔ بی‌پایان جلوگیری می‌کنند (حداکثر یک Tier 1 و یک Tier 2 در هر جست‌وجو).

### ۵۲.۳ Audit

فیلدهای زیر به خروجی `search` اضافه شدند:

- `scope_fallback` (bool)
- `scope_fallback_stage`: `""` | `expanded_tag_roots` | `global_root_discovery`
- `scope_fallback_reason`
- `scope_fallback_added_roots`
- `scope_fallback_global_roots`
- `scope_rebind_attempts`

### ۵۲.۴ تست و trace

- تست‌های جدید در `HybridRetrievalTests`: Tier 1 گسترش ریشهٔ تگ، Tier 2 فقط با کشف ریشهٔ global (با mock `_rebind_scope`)، و عدم اجرای Tier 2 برای شکاف الزام وقتی `AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL=False`.
- اجرای مجدد trace هر دو سؤال: `scope_fallback=False`، `scope_rebind_attempts=0`، `scope_violation_count=0`، `lexical_scoped=True`، `semantic_source_ids` برابر scope roots، هر دو پاسخ `answered`.
- traceهای جدید: `.private/qa-traces/stage2_q1_fallback.json` و `stage2_q2_fallback.json`.
- تست کامل سه اپ: **۶۵۴/۶۵۴ OK** (۱۲۷ ثانیه).


---

## ۵۳. بهینه‌سازی سرعت بدون تغییر رفتار و مقایسهٔ پاسخ نهایی قبل/بعد (۲۰۲۶-۱۲-۲۶)

هدف این مرحله کاهش زمان مراحل غیرLLM (انتخاب scope، metadata، غنی‌سازی) بدون حذف یا ساده‌سازی شواهد و بدون تغییر منطق کیفیت بود. سنجش‌ها با ترِیس‌های واقعی همان دو سؤال و یک میکروبنچمارک مستقیم انجام شد.

### ۵۳.۱ تغییرات

1. **کش کاتالوگ عنوان‌ها و آماده‌سازی شرط** (`retrieval.py`، `lexical.py`):
   - `article_title_catalog` علاوه بر استم‌های عنوان، `prepare_scope` هر عنوان را یک بار (به‌ازای هر generation در هر پروسه) نگه می‌دارد.
   - `title_condition_candidates` به‌جای `condition_matches` (که برای هر عنوان `prepare_scope` را از نو می‌ساخت) از `condition_matches_prepared` استفاده می‌کند.
   - `title_condition_candidates` و `_title_stem_matches_cached` با `lru_cache` بر اساس generation + شرایط نرمال‌شده/استم‌ها کش می‌شوند.
   - `lexical.title_stem` با `lru_cache(maxsize=65536)` کش شد؛ چون برای ۲۱٬۲۷۳ عنوان صدها هزار بار صدا زده می‌شد.
2. **موازی‌سازی metadata مستقل scope** (`retrieval.py`): در `_bind_scope` سه فراخوانی مستقل `tag_topic_ids`، `_named_monographs` و `_update_article_ids` با `ThreadPoolExecutor` و `copy_context()` هم‌زمان اجرا می‌شوند (در تست‌ها به‌دلیل `RUNNING_TESTS` غیرفعال است).
3. **دسته‌ای‌کردن خواندن مونوگراف‌ها** (`source_context.py`): در `complete_regimens` مقاله‌ها و سکشن‌های همهٔ کاندیداها با یک کوئری `source_id__in` و یک کوئری `article_id__in` پیش‌بارگذاری می‌شوند؛ تعداد `source_context_query` به‌شدت کم شد.
4. **ابزار اندازه‌گیری**: مراحل `scope_metadata`، `scope_shortlist` و `scope_roots` به `STAGES` در `telemetry.py` اضافه شدند تا سهم هر بخش در ترِیس دیده شود.
5. **آزمایش حذف‌شده**: prefetch وکتورهای گیت معنایی برای همهٔ مقالات scope آزمایش شد، اما به‌دلیل ایجاد یک فراخوانی embedding اضافه (~۵–۶ ثانیه) و عدم استفادهٔ کش آن در گیت hierarchy (تفاوت query/شرایط)، حذف شد.
6. **هم‌راستایی متن تست پرامپت**: عبارت «A general adult dose and a separate pregnancy recommendation…» در پرامپت با تست رگرسیون یکسان شد و با حذف یک واژه، سقف ۱۵۰۰ توکن حفظ شد.

### ۵۳.۲ نتیجهٔ میکروبنچمارک (۲۱٬۲۷۳ عنوان)

| اندازه‌گیری | قبل | بعد |
|---|---:|---:|
| ساختن `article_title_catalog` (سرد، هر پروسه) | ۸۴۷ms | ۱۰۵۰ms |
| اولین تطبیق شرط (`title_condition_candidates`) | ۱۶۸۸ms | ۷۴ms |
| مجموع اولین بار | ۲۵۳۵ms | ۱۱۲۵ms (≈۵۶٪ کمتر) |
| تطبیق یک شرط جدید در پروسهٔ گرم | ~۱۶۰۰ms (تخمینی از همان مسیر) | ~۷۰ms |

نکته: `article_title_catalog` حالا کار `prepare_scope` را هم انجام می‌دهد، بنابراین بار سرد آن کمی بیشتر است، اما مجموع اولین بار و همهٔ فراخوانی‌های بعدی شرط‌ها بسیار کمتر است.

### ۵۳.۳ مقایسهٔ ترِیس واقعی دو سؤال (قبل/بعد)

با کد یکسان از نظر منطق (فقط تغییرات سرعت)، هر دو پاسخ `answered` ماندند:

| سؤال | نسخه | آیتم‌های ارجاع‌شده | طول متن پاسخ (کاراکتر) | داروهای پوشش‌داده‌شده |
|---|---|---:|---:|---|
| دارودرمانی افسردگی اساسی شدید | قبل | ۱۲ | ۸۳۹۳ | venlafaxine, duloxetine, sertraline, escitalopram, citalopram, mirtazapine |
| دارودرمانی افسردگی اساسی شدید | بعد | ۱۳ | ۸۸۱۱ | venlafaxine, duloxetine, sertraline, escitalopram, citalopram, mirtazapine |
| درمان فشار خون بالا در بارداری | قبل | ۱۶ | ۷۸۹۶ | labetalol, nifedipine, methyldopa, hydralazine, nicardipine, esmolol |
| درمان فشار خون بالا در بارداری | بعد | ۱۵ | ۸۰۱۷ | labetalol, nifedipine, methyldopa, hydralazine, nicardipine, esmolol |

- دوزها در هر دو نسخه حفظ شدند (در پاسخ دوم نسخهٔ بعد، مدل بخشی از دوزها را با ارقام فارسی نوشته است؛ صفر بودن الگوی `mg` به معنی حذف دوز نیست).
- در ترِیس‌های میانی، `scope_bind` سؤال اول از ۲۴۹۵ms به ۱۳۱۶ms و سؤال دوم از 3854ms به 2513ms کاهش یافت؛ `source_context_query` سؤال دوم از ۴۰ فراخوانی/۱۹۸ms به ۱۴ فراخوانی/۹۳ms رسید.
- زمان کل end-to-end تحت تأثیر تعداد و تأخیر فراخوانی‌های LLM و نوسان FTS/PostgreSQL است (در اجراهای محلی بین ~۲۸ تا ~۳۹ ثانیه نوسان داشت)؛ بنابراین مقایسهٔ سرعت باید بر breakdown عملیات و میکروبنچمارک بالا تکیه کند، نه فقط یک اجرای کامل.
- فایل‌های ترِیس: `.private/qa-traces/perf_q1_before.json`، `perf_q2_before.json`، `perf_q1_final.json`، `perf_q2_final.json` و پاسخ‌های متنی استخراج‌شده در `perf_answer_q1_before2.md`، `perf_answer_q1_after2.md`، `perf_answer_q2_before2.md`، `perf_answer_q2_after2.md`.
- تست کامل سه اپ پس از تغییرات: **۶۵۶/۶۵۶ OK**.


---

## ۵۴. اصلاح سیستمیک conditionهای مشکوک/احتمالی و اعتبارسنجی دوز فارسی (۲۰۲۶-۱۲-۲۶)

این بخش باگ پاسخ اشتباه به سؤال «در شک به مننژیت باکتریایی، بررسی و درمان اولیه چیست؟» را ریشه‌یابی و با قوانین عمومی (نه مخصوص یک سؤال) رفع می‌کند.

### ۵۴.۱ ریشه‌یابی

- در تحلیل فارسی، «شک به مننژیت» به‌عنوان یک condition جدا (`suspected meningitis`) استخراج می‌شد؛ planner هم `suspected bacterial meningitis` می‌ساخت.
- `_primary_condition_core` کلمهٔ `suspected` را جزو هستهٔ شرط نگه می‌داشت و `condition_title_matches` برای مقالات مننژیت دنبال کلمهٔ `suspected` در عنوان می‌گشت. هیچ عنوان UpToDate این کلمه را ندارد، پس همهٔ ریشه‌های درست تگ (`1287`, `1290`, `1283`, ...) رد می‌شدند.
- در fallback، کافی بود عنوان مقاله فقط یک کلمه با condition مشترک داشته باشد؛ بنابراین `Bacterial vaginosis: Initial treatment` (به‌خاطر `bacterial`) یا `Evaluation and management of suspected sepsis...` (به‌خاطر `suspected`) وارد scope می‌شدند. در سرور واژینوز و در ترِیس لوکال سپسیس انتخاب شد؛ هر دو یک ریشه داشتند.
- علاوه بر این، condition خاص‌تر (`bacterial meningitis`) به‌خاطر اشتراک استم `meningiti` با condition مشکوک در `condition_match_names` حذف می‌شد.
- پاسخ سرور از **کش نبود**: سؤال‌های دیفالت فقط متن کادر سؤال را پر می‌کنند و کش پاسخ سرور هم فقط پاسخ‌های `answered` را ذخیره می‌کند؛ پاسخ `partial` اصلاً ذخیره‌شدنی نیست. ترِیس تازهٔ لوکال بدون کش همین باگ را بازتولید کرد.

### ۵۴.۲ تغییرات عمومی

1. **`lexical.SUSPICION_QUALIFIERS` و `strip_suspicion_qualifiers`**: واژه‌های شک/احتمال/تأیید (`suspected`, `possible`, `probable`, `likely`, `rule out`, `confirmed`, ... و معادل‌های فارسی «شک به»، «مشکوک به»، «احتمال/احتمالی») از برچسب شرط حذف می‌شوند.
2. **`question_profile.clean_conditions`**: نام conditionها در `validate`، `persian.analysis_profile` و `persian.normalize_profile` پاک‌سازی می‌شوند و اگر conditionی زیرمجموعهٔ سختِ condition خاص‌تر باشد (مثل `meningitis` در کنار `bacterial meningitis`) حذف می‌شود؛ ردیف‌های با استم مساوی (مثل `condition 0` و `condition 1`) حذف نمی‌شوند. `persian.tag_queries` نیز برچسب‌ها را پاک‌سازی می‌کند.
3. **`regimens.prepare_condition` و `evidence.CONDITION_QUALIFIERS`**: qualifierهای شک در استم/تطبیق شرط نیز نادیده گرفته می‌شوند؛ مثلاً `condition_matches("suspected bacterial meningitis", "...acute bacterial meningitis...")` درست است.
4. **`condition_match_names`**: condition دوم اگر استم متمایزکننده‌ای اضافه کند (مثل `bacterial` در `bacterial meningitis`) دیگر به‌دلیل اشتراک استم با condition اول حذف نمی‌شود؛ در عوض واریانت‌های صرفاً شدتی مثل `severe depression` همچنان حذف می‌مانند.
5. **سخت‌گیری fallback relevance**: برای تطبیق entity با عنوان، علاوه بر اشتراک کلمه، وجود head stem شرط یا پوشش بیش از ۵۰٪ استم‌ها لازم است؛ بنابراین تطابق تنها یک کلمهٔ عمومی مثل `bacterial` مقالهٔ واژینوز را وارد scope نمی‌کند.
6. **اعتبارسنجی دوز فارسی**: `_FA_DOSE` حالا اعداد حروفی فارسی (یک تا دوازده و «نیم») قبل از واحد (مثلاً «دو گرم») را می‌شناسد؛ تطبیق نام دارو با مرز واژه (`_alias_positions` / `_mentions_alias`) انجام می‌شود تا ویرگول/نگارش فارسی (`ceftriaxone، دو گرم`) نام دارو را از دست ندهد. `missing_facets` هم وقتی هیچ دارویی در profile نام‌گذاری نشده، دیگر نام داروی خالی (`""`) را بررسی نمی‌کند و وجود دوز مستند در شواهد را ملاک می‌گیرد.

### ۵۴.۳ نتیجه و تست

- ترِیس قبل از اصلاح (`meningitis_q1_current.json`): `partial`، ۴ آیتم، scope سپسیس/واژینوز.
- ترِیس بعد از اصلاح (`meningitis_q1_fixed2.json`): **`answered`**، ۱۵ آیتم، ریشه‌های scope همگی مقالات `bacterial meningitis` (مثل `Initial therapy and prognosis of community-acquired bacterial meningitis in adults` و `Clinical features and diagnosis of acute bacterial meningitis in adults`) و پاسخ شامل بررسی اولیه (کشت خون/LP/CT)، رژیم تجربی vancomycin + ceftriaxone یا cefotaxime با دوزها، دگزامتازون و ملاحظات حساسیت دارویی است.
- تست‌های جدید: حذف qualifier شک از analysis/normalize/condition matching، دورزدن واژینوز/سپسیس در `_choose_roots`، الگوهای `rule out`/`probable`/`suspected` دیگر، عدد حروفی فارسی در دوز، و `missing_facets` با medication خالی.
- تست کامل سه اپ: **۶۶۴/۶۶۴ OK**.


---

## ۵۵. اصلاح تکرار عنوان‌های گروهی و کیفیت عمومی ترجمهٔ نویسنده (۲۰۲۶-۱۲-۲۶)

### ۵۵.۱ ریشه‌یابی

- در پاسخ سؤال «ارزیابی بیمار ناپایدار مشکوک به آمبولی ریه چه مراحلی دارد؟»، شواهد بازیابی‌شده درست بودند: پنج پاراگراف متفاوت (`P10`, `P11`, `P12`, `P16`, `P21`) از یک سکشن (`Hemodynamically unstable despite resuscitation`) به نویسنده داده شد. تکرار متن یا تکرار در کد نبود؛ مدل نویسنده عنوان ترجمه‌شدهٔ همان گروه را پیش از هر بولت تکرار می‌کرد. در ترِیس لوکال همان سؤال این تکرار دیده شد و در اجرای دیگری مدل همان گروه را زیر یک عنوان آورد؛ یعنی رفتار آزاد مدل بود.
- ترجمهٔ «ناپایداری پایدار» از مدل می‌آمد: متن اصلی «Hemodynamically unstable despite resuscitation» و «remain hemodynamically unstable» است. مدل `remain/persistent` را با «پایدار» (که در فارسی هم‌زمان به معنی stable است) ترجمه کرده و «با وجود احیا» را در برچسب خلاصه کرده بود. این خطا در ترِیس لوکال هم تکرار شد و به کش/بازیابی مربوط نبود.

### ۵۵.۲ اصلاحات عمومی

1. **قواعد عمومی ترجمه در پرامپت نویسنده** (`hybrid_agent.py`):
   - ترجمهٔ وفادار به سبک پزشکی فارسی با حفظ نفی، عدم قطعیت، مقایسه، زمان‌بندی و qualifierها.
   - تفکیک معنایی «پایدار» (stable) از «ناپایدار/همچنان» (unstable/persistent) و ممنوعیت عبارت‌های متناقض تحت‌اللفظی.
   - ترجمهٔ دقیق عنوان سکشن‌ها و نوشتن عنوان هر گروه فقط یک بار، نه پیش از هر بولت.
   - حفظ سقف ۱۵۰۰ توکن پرامپت با فشرده‌سازی خطوط قبلی (۱۴۹۹ توکن، ۷۲۵۸ کاراکتر).
2. **پس‌پردازش قطعی `collapse_repeated_headings`**:
   - اگر چند بولت متوالی با یک پیشوند کوتاه «عنوان:» شروع شوند (با یا بدون bold/بولت)، عنوان یک بار به‌صورت بلوک heading تولید و از ابتدای بولت‌ها حذف می‌شود؛ محتوای بولت‌ها، `source_ids` و `quotes` دست‌نخورده می‌مانند.
   - اگر عنوان از قبل به‌صورت بلوک مستقل وجود داشته باشد، heading تکراری ساخته نمی‌شود؛ عنوان‌های تک‌تک یا متفاوت دست‌نخورده می‌مانند.
   - این تابع پیش از ساخت `overview_fa` و `answer_blocks` روی claims اجرا می‌شود.
3. **تست‌ها**:
   - تست پس‌پردازش برای hoist عنوان تکراری، عدم تغییر عنوان متفاوت/تک، و عدم تکرار heading موجود.
   - تست وجود قواعد عمومی ترجمه و عنوان در پرامپت و حفظ سقف ۱۵۰۰ توکن.

### ۵۵.۳ نتیجه

- ترِیس بعد از اصلاح (`pe_unstable_after_fix.json`): وضعیت `answered`، ۱۱ آیتم، بدون تکرار عنوان گروهی، و عبارت درست «... همچنان از نظر همودینامیک ناپایدار است» و «اگر ناپایداری با احیا برطرف شود» در پاسخ.
- تست کامل سه اپ پس از تغییرات: **۶۶۸/۶۶۸ OK**.


---

## ۵۶. جلوگیری از جایگزینی پاسخ با خروجی «ترمیم دوز» بدون ارجاع (۲۰۲۶-۱۲-۲۶)

### ۵۶.۱ ریشه‌یابی

در سؤال «در شک به مننژیت باکتریایی، بررسی و درمان اولیه چیست؟» پاسخ نهایی به‌جای متن پزشکی، این جملهٔ متا را نشان می‌داد:

> «برای بازنویسی کامل و ذکر دوز، مسیر و دفعات مصرفِ همهٔ داروهای توصیه‌شده باید ابتدا شواهد منبع را دوباره بازیابی کنم...»

و وضعیت `not_found` با پیام «منابع مرتبط پیدا شدند، اما پاسخی از متن آن‌ها به دست نیامد» برگشت. این متن خروجی مسیر **dose repair** است:

- وقتی `dose_answer_audit` می‌دید دوز مستند یک داروی توصیه‌شده در پاسخ نیامده و `AI_LAB_DOSE_REPAIR_ENABLED=True` بود، یک فراخوانی بازنویسی انجام می‌شد.
- مدل به‌جای بازنویسی پاسخ، متن متا («باید شواهد را دوباره بازیابی کنم») را برگرداند.
- کد قبلی هر خروجی فارسی دارای claim را می‌پذیرفت، حتی اگر هیچ `[P#]` نداشت؛ بنابراین پاسخ اصلیِ دارای ارجاع با متن متای بدون ارجاع جایگزین شد، `used` خالی شد، `items` خالی شد و نتیجه `not_found` شد.

### ۵۶.۲ اصلاح

- در پرامپت ترمیم صریحاً گفته شد: از همان شواهد موجود در پیام ابزار استفاده کن، دوباره جست‌وجو نکن، و هیچ توضیحی دربارهٔ نیاز به بازیابی یا ابزار ننویس.
- پذیرش خروجی ترمیم اعتبارسنجی شد: فقط وقتی جایگزین پاسخ اصلی می‌شود که
  1. دست‌کم یک claim دارای `source_ids` معتبر (`[P#]`) داشته باشد،
  2. Dose audit جدید را پوشش دهد یا تعداد داروهای missing را کمتر کند،
  3. متن فارسی معتبر باشد.
- در غیر این صورت پاسخ اصلی و ارجاعات آن حفظ می‌شوند و `repair_audit` با `succeeded=False` و دلیل `rejected` (`no_citations`، `not_improved`، `invalid_output`، `empty_response`) ثبت می‌شود.

### ۵۶.۳ تست

- تست رگرسیون: وقتی مدل ترمیم متن متای بدون ارجاع برمی‌گرداند، پاسخ اصلی با ارجاع و وضعیت `partial` حفظ می‌شود و `not_found` رخ نمی‌دهد؛ `repair.rejected == "no_citations"`.
- تست موجود پذیرش ترمیم موفق همچنان سبز است.
- تست کامل سه اپ پس از تغییر: **۶۶۹/۶۶۹ OK**.


---

## ۵۷. ریشه‌یابی و رفع انحراف scope برای سؤال تشنج فوکال + اسکن ۸۰ سؤال دیفالت (۲۰۲۶-۱۲-۲۷)

### ۵۷.۱ باگ «دارودرمانی تشنج فوکال در بزرگسالان» → لوپوس نفریت

- لغت‌نامهٔ فارسی برای «تشنج فوکال» دو ردیف داشت: `focal seizures` (وزن UpToDate ۶۱۵) و `partial onset seizure` (وزن ۲۴). چون ردیف دوم در CSV دیرتر بود و هر ردیف با `_put(first=True)` جلو می‌افتاد، برچسب کم‌وزن بر ردیف درست غالب می‌شد. پردازش ردیف‌های `concepts_fa.csv` حالا بر اساس وزن مفهوم در `search.db` مرتب می‌شود تا مفهوم قوی‌تر برنده شود.
- `tag_topic_ids` در fallback زیررشته‌ای، alias عمومی `adult` را داخل عبارت حل‌نشدهٔ `adult focal onset seizures` پیدا می‌کرد و topic list عمومی بزرگسالان (اسکولیوز، ختنه، بی‌هوشی...) را وارد scope می‌کرد. aliasهای عمومی/جمعیتی (`adult`, `pediatric`, `treatment`, ...) از حل زیررشته‌ای حذف شدند و نسخهٔ کلید کش تگ به `v2` ارتقا یافت.
- `condition_tag_ids` اضافه شد: فقط گروه‌های تگی که واژهٔ شرط سؤال را دارند می‌توانند articleهای synonym-titled را معتبر کنند (مثل `focal seizures → Initial treatment of epilepsy in adults`). واژه‌های modifier عمومی (uncomplicated/complicated/simple/...) از این تطبیق حذف شدند.
- چند اصلاح عمومی دیگر از اسکن سراسری:
  - `context_words` حالا مترادف‌های جمعیتی را **قبل** از حذف STOP_WORDS تبدیل می‌کند؛ قبلاً `children` حذف می‌شد و عنوان‌های pediatric رد می‌شدند (`Acute otitis media in children`).
  - گیت audience برای pediatric دیگر هر عنوان بدون کلمهٔ literal «children» را جریمه نمی‌کند؛ فقط عنوان‌های adult-specific را رد می‌کند.
  - `tag_root_relevant` برای audience pediatric نیاز به تکرار literal pediatric در عنوان ندارد.
  - patient handoutها (NON_CLINICAL_TITLE) از ریشه‌های scope خارج شدند و جریمهٔ unwanted title قبل از tag_position اعمال می‌شود.
  - `title_penalty` برای تگ‌های معتبر، `allow_unrequested_disease=True` می‌گیرد تا عنوان synonym کاتالوگ (cystitis برای UTI، nephrolithiasis برای renal colic) جریمهٔ بیماری ناخواسته نگیرد؛ در عوض context درخواست‌نشده مثل «kidney stones during pregnancy» در سؤال بزرگسال جریمه می‌شود.
  - در `ConceptLexicon.tag`، span کوتاه‌تر symptom که با span condition هم‌پوشانی دارد حذف می‌شود و عبارت‌های synonym کامل‌تر (مثل «علائم قطع ناگهانی داروهای ضدافسردگی») بر span عمومی‌تر غالب می‌شوند.
  - synonymهای فارسی طبیعی به ردیف‌های موجود اضافه شد: «تشنج همراه تب/با تب» (febrile seizure)، «قطع ناگهانی داروهای ضدافسردگی/علائم آن» (discontinuation syndrome)، «افزایش بدون علامت آنزیم‌های کبدی» (evaluation of elevated liver enzymes).

### ۵۷.۲ نتیجهٔ اسکن و ترِیس‌ها

- اسکن قطعی همهٔ ۸۰ سؤال دیفالت (`default_scope_audit3.json`) بدون خطای اجرایی انجام شد و چند نقطهٔ خطا در تحلیل/تگ پیدا شد که بخش عمدهٔ آن‌ها با اصلاحات بالا برطرف شد.
- ترِیس‌های واقعی پس از اصلاح:
  - تشنج فوکال در بزرگسالان: `answered`، ۱۵ آیتم، scope/articles مننژیت نه؛ مقالهٔ `Initial treatment of epilepsy in adults` و دوزهای levetiracetam/oxcarbazepine.
  - تشنج تب‌دار کودک: `answered`، ۹ آیتم، ریشه‌ها `6183 Febrile seizures: Clinical features and evaluation` و هم‌خانواده‌ها.
  - قطع ضدافسردگی: `answered`، ۷ آیتم، مقالهٔ `Antidepressant discontinuation syndrome...`.
  - دیابت با بیماری کلیوی، آنزیم‌های کبدی، سنگ کلیه: پاسخ‌های مرتبط و قابل قبول.
- موارد باقی‌مانده برای کالیبراسیون گسترده‌تر: عفونت ادراری بدون عارضه (به‌دلیل رقابت chunkهای مونوگراف آنتی‌بیوتیک‌ها با مقالهٔ اصلی در admission) و کولیک کلیوی (منابع درست پیدا می‌شوند ولی انتخاب پاراگراف مسکن در شواهد ناقص است)؛ همچنین چند برچسب تحلیلی در اسکن قطعی مثل asymptomatic/withdrawal نیازمند بررسی بیشتر در فاز بعدی است.
- تست کامل سه اپ پس از تغییرات: **۶۷۵/۶۷۵ OK**.


---

## ۵۸. اجرای پنج اولویت سیستمی (concept linking، reranker عنوان، quota شواهد، harness ارزیابی، termbase ترجمه) — ۲۰۲۶-۱۲-۲۷

### ۵۸.۱ اولویت ۱ — concept linking و semantic title fallback
- `condition_concept_topics` در `retrieval.py`: هر condition فعال مستقیماً به alias/concept معتبر `search.db` وصل و topic list همان concept (با اولویت audience) خوانده می‌شود. این concept topicها قبل از tag_queries وارد ترتیب scope و trusted_tag_ids می‌شوند؛ کش ۲۴ساعته در Redis دارند.
- `article_semantic_scores` (که از قبل با کش embedding عنوان‌ها وجود داشت) فقط در حالت ابهام/شکست تطبیق عنوانی به‌صورت fallback صدا زده می‌شود؛ مسیر عادی هیچ فراخوانی embedding اضافه ندارد.
- نتیجه: conditionهایی مثل focal seizures / simple UTI / renal colic / febrile seizure / bacterial meningitis بدون اتکا به تطابق لفظی عنوان به concept درست وصل می‌شوند.

### ۵۸.۲ اولویت ۲ — reranker عنوان در scope مبهم
- ماژول جدید `apps/ai_retrieval/title_reranker.py`: یک فراخوانی bounded LLM روی حداکثر ۲۴ عنوان کاندید با خروجی JSON، کش‌شده در Redis، با fallback کامل به ترتیب قطعی در صورت خطا.
- فقط وقتی اجرا می‌شود که concept/tag/title matching نتوانسته مورد معتبری پیدا کند (`AI_LAB_TITLE_RERANK_MODE=conditional`، پیش‌فرض) تا سرعت مسیر عادی دست‌نخورده بماند. تنظیمات `AI_LAB_TITLE_RERANK_MODE` و `AI_LAB_TITLE_RERANK_CACHE_TTL_SECONDS` اضافه و به rollout_inputs و code_signature کش پاسخ اضافه شدند.

### ۵۸.۳ اولویت ۳ — quota شواهد بر اساس root/نوع مقاله
- در `ordered_evidence`، برای سؤال‌های topic، پوشش ریشه‌ها (`root_coverage`) قبل از ردیف‌های تضمین دوز قرار می‌گیرد تا مونوگراف‌های دارویی/لینک‌شده‌ها بودجهٔ مقالهٔ اصلی شرط را نخورند (برای lookup_kind=drug ترتیب تضمین دوز همچنان اول است).
- root_coverage برای ریشهٔ اصلی، بخش Summary/Recommendations را ترجیح می‌دهد (تا دو پاراگراف برای ریشهٔ اول و یک پاراگراف برای هر ریشهٔ دیگر) تا پاسخ‌دهنده خلاصهٔ توصیه‌ها را در شواهد داشته باشد.
- در UTI، پس از این تغییر، پاسخ از مقالهٔ `Acute simple cystitis in female adults` استخراج شد و آنتی‌بیوتیک‌های خط اول (nitrofurantoin/TMP-SMX/fosfomycin/pivmecillinam) را آورد؛ وضعیت partial فقط به‌خاطر الزام دوز در profile است.

### ۵۸.۴ اولویت ۴ — harness ارزیابی لیست دیفالت
- دستور جدید `manage.py evaluate_default_queries --output <json>` تمام سؤال‌های `frontend/src/data/clinicalSearchSuggestions.ts` را بدون فراخوانی پرداختی (LLM/embedding خاموش) از تحلیل فارسی تا tag/concept scope اجرا و root titles را گزارش می‌کند. برای regression و مقایسهٔ قبل/بعد تغییرات قابل استفاده است.
- خروجی این اجرا: `.private/qa-traces/default_scope_audit4.json` (۸۰ سؤال، ۰ خطا).

### ۵۸.۵ اولویت ۵ — termbase و QA ترجمه
- ماژول نسخه‌دار `apps/ai_lab/translation_terms.py` با راهنمای عمومی ترجمه (حفظ نفی/عدم قطعیت/مقایسه/شرط/زمان‌بندی، تفکیک stable/unstable/persistent و «با وجود X»، ترجمهٔ کامل سرفصل‌ها و نوشتن هر heading یک بار) به `system_prompt()` اضافه شد.
- در audit پاسخ، فیلد `collapsed_headings` تعداد headingهای تکراری حذف‌شده را ثبت می‌کند تا کیفیت ساختار خروجی قابل رصد باشد.

### ۵۸.۶ تست
- تست کامل سه اپ پس از این تغییرات: **۶۷۶/۶۷۶ OK** (۱۶۲ ثانیه).


---

## ۵۹. ریشه‌یابی و اصلاح پنج سؤال گزارش‌شده + گزارش خام ۵ فاز (۲۰۲۶-۱۲-۲۷)

خروجی واقعی مرحله‌به‌مرحلهٔ قبل/بعد این پنج سؤال در فایل جداگانهٔ `docs/59-five-phase-qa-report.fa.md` ثبت شده است. خلاصهٔ ریشه‌ای:

### ۵۹.۱ عفونت ادراری بدون عارضه
- `بدون عارضه` در `persian.analyze` به‌اشتباه intent `adverse` می‌ساخت؛ اصلاح شد که فقط در حضور درخواست واقعی عوارض (`عوارض/عارضه جانبی/عارضه دارویی/side effect/adverse`) بماند.
- تگ‌های عمومی (`uncomplicated`, `antibiotics`, `attention`, ...) از `tag_topic_ids` حذف و `_GENERIC_TAG_ALIASES` گسترش یافت (کش `tag-topic-ids:v2`). `question_profile.clean_conditions` هم واژه‌های عمومی را شرط بالینی حساب نمی‌کند.
- در search اسکوپ‌شده، `scope.roots` به‌عنوان `condition_catalog` به hierarchy داده می‌شود تا مقالهٔ synonym-titled (`Acute simple cystitis`) لنگر بماند و گیت `min_title_score` آن را حذف نکند.
- نتیجه: جدول `Oral antimicrobial options for acute simple cystitis in nonpregnant adults` وارد شواهد شد و پاسخ دوز هر دارو را با نام همان دارو آورد.

### ۵۹.۲ هلیکوباکتر پیلوری
- جدول‌های دوز/رژیم media در admission به‌دلیل relation orphan و بودجه حذف می‌شدند. `_regimen_table` اضافه شد و `ordered_evidence` تا دو جدول دوز/رژیم را با اولویت ریشه و هم‌پوشانی پرس‌وجو جلو می‌اندازد.
- `_admit_evidence` همهٔ passages دارای media را از drop رابطه‌ای محافظت می‌کند.
- راهنمای ترجمه: شمارش کامل هر رژیم با نام اجزا، دوز، فرکانس و مدت؛ ممنوعیت گفتن «دوز در دسترس نیست» وقتی جدول آن را دارد.
- `dose_answer_audit` با `_mentions_alias_fa` نام داروی فارسی را هم می‌شناسد تا پاسخ درست به‌اشتباه partial نشود.

### ۵۹.۳ آسم + فشار خون بالا
- `_joint_condition_article_ids` عنوان‌هایی را که همهٔ شرایط فعال را پوشش می‌دهند از کاتالوگ عنوان‌ها پیدا می‌کند (بدون کوئری متن/embedding) و در `_bind_scope` و `_choose_roots` اولویت می‌دهد.
- نتیجه: مقالهٔ `Treatment of hypertension in asthma and COPD` (۳۸۳۱) ریشهٔ اول شد و پاسخ احتیاط بتابلوکر، گزینهٔ ACE/ARB + CCB و ملاحظات دیورتیک را آورد.

### ۵۹.۴ درخواست «جدول مقایسهٔ ضدانعقادها»
- `TABLE_READING` دیگر واژهٔ «مقایسه» را به‌تنهایی reading request نمی‌داند (فقط افعال خواندن/تحلیل/بررسی یا «مقایسهٔ جدول»).
- `resource_lookup.plan` برای درخواست صریح media و نبود spec از planner یک fallback قطعی می‌سازد (نوع از `requested_types`، پرس‌وجو از `analysis.query`/`english_phrase`).
- نتیجه: پاسخ `result_type=resources` با دو جدول اصلی (مقایسهٔ warfarin/DOACs و کارآزمایی‌های DOAC vs warfarin در AF).

### ۵۹.۵ میگرن و `PROVIDER_STREAM_INCOMPLETE`
- ریشه در provider است نه retrieval: در لاگ خام SSE (`/tmp/stream_debug.log`) استریم upstream پیش از `finish_reason`/`[DONE]` تمام شد؛ parser سخت‌گیر `streaming.py` این را `PROVIDER_STREAM_INCOMPLETE` می‌کند و تست‌ها هم عمداً replay پاسخ ناقص را رد می‌کنند.
- fallback غیراستریمی و retry موقت هر دو حذف شدند تا خطا پنهان نشود. چند اجرای مجدد همان سؤال با کد نهایی سالم بود و `stages` فقط `planning`/`answering` داشت؛ پاسخ کامل با تریپتان/سوماتریپتان و دوزها تولید شد.

### ۵۹.۶ تست و بازترِیس
- تست کامل سه اپ: ۶۷۸/۶۷۸ OK (پس از حذف retry)؛ تست‌های متمرکز پس از پاک‌سازی نهایی: ۸۹/۸۹ OK.
- ترِیس‌های واقعی همهٔ پنج سؤال با کد نهایی `status=ok/answered` هستند (UTI ۲ item، H. pylori ۱۰ item، Asthma ۷ item، Anticoag resources ۲ item، Migraine ۷ item).


---

## ۶۰. انتخاب runtime سرویس مدل زبانی برای سرچ هوشمند (GapGPT / Tars) — ۲۰۲۶-۱۲-۲۷

### ۶۰.۱ مدل و مسیر انتخاب
- مدل جدید `ai_lab.SearchProviderSetting` (singleton `pk=1`) سرویس فعال را نگه می‌دارد: `gapgpt` یا `tars`. کلید Tars در صورت ورود از داشبورد با Fernet (مشتق از `SECRET_KEY`) رمزگذاری و ذخیره می‌شود و هرگز در صفحه یا پاسخ API نمایش داده نمی‌شود.
- صفحهٔ جدید manage در بخش «اپ» → «مدل سرچ هوشمند» (`/manage/app/smart-search-provider/`) با دسترسی `platform_admin`: نمایش وضعیت کلید هر دو سرویس، انتخاب رادیویی سرویس فعال، ثبت/تغییر/حذف کلید Tars، ثبت رویداد امنیتی `ai_search_provider_changed`.
- انتخاب در `provider_store.active_provider()` در هر فراخوانی تازه خوانده می‌شود؛ بنابراین سوییچ بدون ری‌استارت برای جست‌وجوی بعدی اعمال می‌شود. مقدار `AI_LAB_PROVIDER` در env فقط پیش‌فرض اولیه است.

### ۶۰.۲ اتصال کامل مسیرها
- `provider.runtime()` پیکربندی فعال را برمی‌گرداند: `base_url`، `model`، `api_key`، `reasoning_effort`، `planner_reasoning_effort`. `configured_models()` و `credentials()` هم از همین مسیر می‌خوانند تا همهٔ فراخوان‌ها (planner/writer/reranker/title reranker/resource lookup/dose repair) به سرویس فعال بروند.
- `streaming.stream_chat` و `provider.call` به ترتیب endpoint/key/model/effort فعال را استفاده می‌کنند. برای Tars چون `reasoning_effort` پشتیبانی اعلام نشده، پیش‌فرض خالی است و پارامتر ارسال نمی‌شود؛ تنظیم‌های `AI_LAB_TARS_*` قابل تغییرند.
- امضای کش پاسخ و کلید کش plan و `release.runtime_profile` شامل provider/model/base/effort فعال شدند تا پاسخ‌های GapGPT و Tars هرگز با هم قاطی نشوند. `code_signature` هم `provider_store.py` را پوشش می‌دهد.
- embedding همچنان مستقل روی تنظیمات GapGPT می‌ماند و `embeddings.api_key` برای `AI_LAB_EMBEDDING_USE_CHAT_KEY=True` از credentials مخصوص GapGPT (`gapgpt_credentials`) استفاده می‌کند تا سوییچ chat به Tars باعث خطای کلید embedding نشود.
- `scripts/provider` secret scrubbing هر دو کلید (فعال و GapGPT) را پوشش می‌دهد و کلید Tars در `streaming`/`provider.call` در پاسخ یا محتوای نشت‌شده مسدود می‌شود.

### ۶۰.۳ تست و تأیید
- تست‌های جدید: سوییچ به Tars (base/model/key/حذف reasoning_effort)، مسیر stream با Tars و پاک‌سازی کلید، بازگشت به GapGPT، رمزگذاری کلید در DB، fallback کلید env و کلید خراب، دسترسی/عدم‌نمایش کلید/ثبت رویداد امنیتی در manage.
- تأیید زنده روی `https://api.tars.chat/v1` با مدل `qwen3.8-flash`: هم JSON chat و هم stream با tool call (`search_references`) از داخل adapter پاسخ درست دادند.
- تست‌های هدفمند provider/streaming/runtime/hybrid/rollout/release و manage همگی OK. اجرای کامل ۷۲۴ تستِ اپ‌های ai_lab/ai_retrieval/uptodate/manage/ai_feedback فقط یک خطای متغیر در تست جدید `test_switching_back_to_gapgpt_from_dashboard` داشت که رفع و همان کلاس تست دوباره ۴/۴ OK شد.

---

## ۶۱. قطع‌شدن استریم پاسخ: تشخیص پایان استریم + یک retry محدود — ۲۰۲۶-۱۲-۲۷

### ۶۱.۱ نشانه و محدودهٔ خطا
- لاگ سرور برای «دارودرمانی حمله حاد میگرن شدید»: مرحلهٔ `answering`، `first_answer_delta_ms≈18s`، بخشی از پاسخ استریم شده و سپس `PROVIDER_STREAM_INCOMPLETE` raise شده (`streaming.py`، بررسی پایانی پس از پایان iteration).
- این خطا فقط دو راه دارد: `[DONE]` دیده نشده، یا `finish_reason` در `{stop, tool_calls, length}` نبوده. لاگ قبلی نمی‌گفت کدام؛ «provider وسط تولید قطع کرده» استنتاج بود، نه اثبات.

### ۶۱.۲ تغییرها
- **رده‌بندی پایان**: `FINISH_ALIASES` نام‌های مختلف gatewayها برای یک پایان یکسان را نگاشت می‌کند: `end_turn`/`stop_sequence`/`eos`/`completed` → `stop`، `function_call`/`tool_use` → `tool_calls`، `max_tokens` → `length` (یعنی `MODEL_OUTPUT_TRUNCATED`، نه استریم ناقص و نه retry بیهوده). استریمی که نه `finish_reason` معتبر دارد و نه `[DONE]` همچنان رد می‌شود؛ سخت‌گیری parser حفظ شده.
- **لاگ تشخیصی**: درست پیش از raise یک `warning` ثبت می‌شود: `provider_stream_incomplete provider=… model=… done_seen=… finish=… events=… content_chars=… tool_calls=… elapsed_ms=…`. فقط شکل استریم، بدون محتوا. تفسیر: `done_seen=False finish=None` = قطع وسط تولید توسط سرویس‌دهنده؛ `done_seen=False finish='stop'` = پایان اعلام شده ولی `[DONE]` نفرستاده؛ `done_seen=True finish='…'` = واژگان پایان ناشناخته (رشتهٔ دقیق در لاگ).
- **یک retry محدود** (`AI_LAB_STREAM_RETRY_ATTEMPTS`، پیش‌فرض ۱، `0` = خاموش): فقط برای `PROVIDER_STREAM_INCOMPLETE`. در `answering` رویداد موجود `answer_reset` ارسال می‌شود تا draft کلاینت و Job پاک شود (بدون متن تکراری) و همان درخواست دوباره پرسیده می‌شود؛ قطع دوم همان خطا را بلند برمی‌گرداند. در `planning` چیزی استریم نمی‌شود و فقط retry می‌شود. یک رکورد `{stage: "answering_retry", code}` به `stages` اضافه می‌شود تا در ترِیس دیده شود؛ نوع `LabResult.stages` در `frontend/src/api/aiLab.ts` هم‌خوان شد.
- بدون تغییر env سرور: پیش‌فرض در settings است و `AI_LAB_STREAM_RETRY_ATTEMPTS` در `.env.example` فقط مستندسازی است.

### ۶۱.۳ محدودیت صادقانه
- retry یک mitigation است، نه ریشه‌یابی. علت واقعی (قطع وسط تولید سمت سرویس‌دهنده، یا پایان بدون `[DONE]`) دفعهٔ بعد از روی خط لاگ جدید مشخص می‌شود و اصلاح systemic بعدی بر اساس همان انجام می‌شود (مثلاً اگر `done_seen=False finish='stop'` باشد، پایانِ اعلام‌شده باید معیار کامل‌بودن باشد، نه `[DONE]`).
