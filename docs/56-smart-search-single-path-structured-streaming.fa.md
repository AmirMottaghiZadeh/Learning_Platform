# اصلاحات سرچ هوشمند: یک مسیر واحد، نام تجاری، تکمیل دوز و استریم ساختاریافته

تاریخ: ۲۰۲۶-۱۲-۲۹

این سند چهار اصلاح انجام‌شده در پایپ‌لاین سرچ هوشمند را ثبت می‌کند: حذف کامل مسیر fast، قطعی‌سازی مسیر/پاسخ، نگاشت نام تجاری ایرانی به ژنریک، تکمیل و audit دوز داروهای توصیه‌شده، و استریم بلوک‌محور با سایتیشن.

## ۱. حذف کامل مسیر fast

ریشهٔ اختلاف دو پاسخ به سؤال یکسان، وجود دو مسیر `fast` و `legacy` و انتخاب بین آن‌ها بر اساس خروجی مدل پلنر بود. مسیر fast کاملاً حذف شد تا سرچ هوشمند فقط یک پایپ‌لاین داشته باشد: جست‌وجوی سلسله‌مراتبی چندپرسشی با `source_context`، `complete_mentioned_drugs`، `ordered_evidence` و rerank.

- `backend/apps/ai_retrieval/fast_retrieval.py` حذف شد.
- `hybrid_agent._answer_agent_loop` فقط `retriever.search(...)` را صدا می‌زند؛ `routing` در audit همیشه `legacy` یا `legacy_media` است.
- تنظیمات `AI_LAB_FAST_*`، `AI_LAB_DECOMPOSE_*` و `AI_LAB_ENRICHMENT_MODE` از `config/settings/base.py` و `backend/.env.example` حذف شدند. متغیرهای قدیمی در env سرور بی‌اثرند و می‌توانند حذف شوند.
- `response_cache.rollout_inputs` فقط تنظیمات فعال را دارد و `fast_retrieval.py` از `code_signature` حذف شد.
- دستورهای `evaluate_smart_search` و `evaluate_clinical_bank` فقط `--mode legacy` را می‌پذیرند؛ `diagnose_smart_search` فیلدهای fast را دیگر گزارش نمی‌کند.
- `reranker.should_rerank`: حالت `conditional` فقط به‌عنوان نام قدیمی `AI_LAB_RERANK_ENABLED` حفظ شد؛ منطق آستانهٔ مخصوص fast حذف شد.

## ۲. قطعی‌سازی (determinism)

- تنظیم جدید `AI_LAB_TEMPERATURE` (پیش‌فرض خالی): اگر مقدار عددی داشته باشد در درخواست‌های planner، reranker و writer به‌صورت `temperature` ارسال می‌شود. پیش‌فرض خالی است چون ارائه‌دهندهٔ luna پارامتر temperature را نمی‌پذیرد؛ برای ارائه‌دهنده‌ای که آن را می‌پذیرد می‌توان مثلاً `0` ست کرد.
- `AI_LAB_TEMPERATURE` به `rollout_inputs` و `_plan_key` اضافه شد تا تغییر آن کش را باطل کند.
- `AI_LAB_PLAN_CACHE_TTL_SECONDS` پیش‌فرض از ۳۰۰ به ۳۶۰۰ ثانیه رسید؛ rerank cache همان ۳۶۰۰ ثانیه است.
- در `dose_answer_audit` و `missing_facets`، نبود دوز مستند برای هر داروی توصیه‌شده با شواهد دوز، facet `dose` را به `missing` اضافه می‌کند و وضعیت پاسخ `partial` می‌شود.

## ۳. نگاشت نام تجاری ایرانی به نام ژنریک

ماژول جدید `backend/apps/ai_lab/brands.py` جدول `IranDrugBrand` را می‌خواند و در کش `ai_lab` (۶ ساعت) نگه می‌دارد:

- `brand_name` / `generic_name` بدون فرم دارویی و دوز → `ingredient_name` (نام ژنریک انگلیسی).
- تطبیق لاتین با n-gram نرمال‌شده (بلندترین اول) و تطبیق فارسی با اسکلت تلفظ (`search_concepts.letters_fa/skeleton`) و پنجره‌های ۱ تا ۳ کلمه‌ای؛ کلمات مصرف‌شده توسط لексикон و کلمات پرسشی رایج نادیده گرفته می‌شوند و برای جلوگیری از مثبت کاذب حد شباهت اعمال می‌شود.
- اتصال‌ها:
  - `persian.analyze`: هر برند شناسایی‌شده به‌عنوان `subject` از نوع `drug` با `en` ژنریک اضافه می‌شود (جایگزین خوانش اشتباه لексикон برای همان سطح).
  - `persian.english_terms`: نام لاتین برند در `profile.medications` به ژنریک تبدیل می‌شود.
  - `monographs.bare_name`: پرسش تک‌برندی («سل‌سپت»، «Cellcept») مستقیم به مونوگراف ژنریک می‌رود.

## ۴. تکمیل و audit دوز داروهای توصیه‌شده

در سؤال‌های درمان عمومی که نام دارو در متن سؤال نیست، داروهای توصیه‌شده از جمله‌های توصیه‌ای شواهد استخراج می‌شوند:

- `hybrid_agent._treatment_drug_names(passages, retriever)` با `drug_name_catalog` و `regimens.treatment_drugs` نام داروهای توصیه‌شده را به `regimen_drugs` اضافه می‌کند.
- `ordered_evidence` و `_rerank_pinned_ids` تا ۶ داروی توصیه‌شده را برای ردیف‌های دوز پین می‌کنند.
- `dose_answer_audit` با `AI_LAB_DOSE_AUDIT_MAX_DRUGS` (پیش‌فرض ۶) همهٔ داروهای توصیه‌شده با دوز مستند را بررسی می‌کند، نه فقط دو داروی اول؛ نبود دوز در پاسخ → `missing=["dose"]` و وضعیت `partial`.
- سقف‌های `complete_mentioned_drugs` افزایش یافت: `AI_LAB_DRUG_FACT_MAX_DRUGS=10`، `MAX_TOKENS=3200`، `MAX_PARAGRAPHS=32` تا مونوگراف داروهای توصیه‌شده در سؤال‌های چنددارویی جا بماند.

## ۵. استریم ساختاریافتهٔ بلوک‌محور

- ماژول جدید `backend/apps/ai_lab/answer_stream.py` (`AnswerBlockStream`): متن خام writer را بافر می‌کند، با همان مرزهای `_BLOCK_SPLIT` بلوک‌های کامل را جدا می‌کند، هر بلوک را از `_claims` عبور می‌دهد و رویداد `answer_block` را با `{text_fa, source_ids, quotes}` و `citations` حل‌شده ارسال می‌کند. متن ناتمام همچنان با `answer_delta` می‌آید.
- رویداد `answer_reset` (retry یا شواهد جدید) بافر/شمارهٔ بلوک را صفر و در فرانت‌اند بلوک‌ها و پیش‌نویس را پاک می‌کند.
- `views.py` و `jobs.public` فیلد `answer_blocks_draft` را برای اتصال مجدد ذخیره/برمی‌گردانند؛ `DraftBuffer` رویداد `answer_block` را بلافاصله و پس از flush دلتاهای قبلی منتشر می‌کند.
- فرانت‌اند (`AiLabScreen.tsx`) بلوک‌های کامل‌شده را در حالت running با همان کارت نهایی (نقل‌قول و چیپ منبع) رندر می‌کند و فقط بلوک ناتمام را به‌صورت متن در حال نوشتن نشان می‌دهد.

## تست‌ها و استقرار

- تست‌های هدفمند: `test_brands`, `test_answer_stream`, `test_phase0_rollout`, `test_phase6_routing_validation`, `test_phase1_dosing`, `test_phase5_decomposition`, `test_phase7_streaming`, `test_hybrid_agent`, `test_persian`, `test_draft_buffer`, `test_durable`، `test_runtime`, `test_release`, `test_streaming`, `test_stream_tail`, `test_phase6_regressions`, `test_phase2_prompt`, `test_phase3_quotes` و مجموعهٔ `apps.ai_lab` و `apps.ai_retrieval`.
- `npm run typecheck` و `npm run build:web` برای فرانت‌اند.
- migration جدید لازم نیست. `IranDrugBrand` باید روی سرور import شده باشد (`manage.py import_iran_brands --path=...`).
- متغیر env جدید اختیاری: `AI_LAB_TEMPERATURE` (خالی برای luna؛ برای مدل‌هایی که temperature را می‌پذیرند می‌توان `0` گذاشت). متغیرهای `AI_LAB_FAST_*`، `AI_LAB_DECOMPOSE_*` و `AI_LAB_ENRICHMENT_MODE` دیگر خوانده نمی‌شوند.
