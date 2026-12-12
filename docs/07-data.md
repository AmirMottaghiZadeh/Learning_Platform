# ۷. داده: منبع‌ها، ایمپورت، اکسپورت و بستهٔ آفلاین

دادهٔ محتوایی فارمنتا از چند پایپلاین و اسکرپر بیرون از این مخزن می‌آید. این فایل توضیح می‌دهد هر داده کجاست، چطور وارد دیتابیس محلی و سرور می‌شود، و همهٔ دستورهای مربوط چه گزینه‌هایی دارند.

هر دستور مدیریتی از پوشهٔ `backend` اجرا می‌شود:

```bash
cd backend
.venv/bin/python manage.py <دستور> [گزینه‌ها]      # لپ‌تاپ
python manage.py <دستور> [گزینه‌ها]                # کنسول سرویس بک‌اند در رانفلر
```

> **قاعدهٔ ایمنی:** هر ایمپورتی که `--dry-run` دارد، اول با همین گزینه اجرا شود. پیش از هر کار پرخطر روی سرور (`--prune`، ایمپورت جایگزین‌کننده، `reset`) بکاپ بگیرید ([09-operations.md](09-operations.md#بکاپ-و-بازیابی)).

## منبع‌ها

| داده | منبع روی لپ‌تاپ | چطور به سرور می‌رسد | کجا ذخیره می‌شود |
|---|---|---|---|
| داروها و خلاصه‌های بالینی | `/home/amir/Documents/openfda/pipeline_v2/pipeline_v2.db` (پایپلاین openFDA، حدود ۲٫۳ گیگ) | روی لپ‌تاپ `import_openfda`، بعد `export_openfda_db` ← `import_openfda_db` روی سرور ([بالا](#انتقال-داروها-به-سرور-با-فایل-قابل‌حمل))، یا `import_openfda` مستقیم با `DATABASE_URL` سرور | Postgres: `drugs_*` |
| مکمل‌ها و گیاهان دارویی | `/home/amir/Documents/openfda/pipeline_v2/supplements_herbal/supplements_herbal.db` (حدود ۳۶ مگ) | روی لپ‌تاپ `import_supplements`، بعد `export_supplements_db` ← `import_supplements_db` روی سرور | Postgres: `supplements_*` |
| گروه‌های ATC سطح ۱ و ۲ | `backend/apps/drugs/atc_reference.py` (داخل کد) | خودکار، هر شروع کانتینر | Postgres: `drugs_atccategory` |
| کد ATC تکمیلی | `backend/apps/drugs/data/atc_supplement` | `apply_atc_supplement` | Postgres |
| ماشین‌حساب‌ها | `backend/data/calculators.sqlite` (پایپلاین ترجمه) | `export_reference_db` ← `import_calculators_db` | Postgres: `calculators_*` |
| تنظیم دوز اطفال | `/home/amir/Documents/Medscape/peds_dose/` | `node frontend/scripts/sync-pediatric-dose.mjs`، سپس تست و انتشار هماهنگ بک‌اند و اپ | `backend/apps/calculators/data/pediatric-dose.json` + موتور مستقل فرانت‌اند؛ بدون ایمپورت SQL |
| بیماری‌ها و گایدلاین‌های Medscape | `/home/amir/Documents/Medscape/...` (JSON و تصویر اسکرپر) | `export_reference_db` ← `import_diseases_db` / `import_guidelines_db` | Postgres: `medscape_*` (تصویرها داخل دیتابیس) |
| سؤال‌ها و نکته‌های آموزشی مشترک | `/home/amir/Documents/openfda/study_content/study_content.db` (ساختهٔ مدل‌های زبانی) | `import_study_content` ← `export_study_content_db` ← `import_study_content_db` | Postgres: `quiz_bankquestion`، `flashcards_flashcardfact` |
| UpToDate | `/home/amir/Documents/UpToDate/` (حدود ۲٫۷ گیگ SQLite) | `migrate_uptodate_to_mysql` | MySQL (`UPTODATE_MYSQL_URL`) |
| Lexicomp | `/home/amir/Documents/Lexicomp_Drug_Interactions/` (`interact.db` حدود ۹۵ مگ، `info.json`) | کپی دستی فایل‌ها روی دیسک سرویس بک‌اند | دیسک (`LEXICOMP_DB_DIR`) |
| بستهٔ آفلاین | از همان فایل‌های UpToDate و Lexicomp | `build_offline_package` و آپلود دستی | Object Storage |
| فایل‌های قابل‌حمل | `/home/amir/Documents/pharmenta-reference-data/` (`calculators.db`، `guidelines.db`، `diseases.db`، `study_content.db`، و بخش‌های داروها در `openfda/`) | آپلود و ایمپورت | — |

حجم دادهٔ دیتابیس محلی در آبان ۱۴۰۵ (برای مقایسه بعد از هر ایمپورت):

| جدول | ردیف |
|---|---|
| `drugs_ingredient` | 1,794 |
| `drugs_ingredientprofilesection` | 21,528 |
| `drugs_atccode` | 590 |
| `drugs_atccategory` | 98 |
| رابطهٔ ماده و ATC | 2,022 |
| `calculators_calculator` | 483 |
| `medscape_article` | 3,199 بیماری + 808 گایدلاین |
| `medscape_articleimage` | 10,605 |
| `quiz_bankquestion` | 6,789 |
| `flashcards_flashcardfact` | 18,556 |

## فهرست همهٔ دستورهای داده

| دستور | اپ | کار | زمان اجرا |
|---|---|---|---|
| `migrate` | Django | ساختار جدول‌ها | خودکار، هر شروع کانتینر |
| `ensure_uptodate_search_index` | uptodate | ایندکس جست‌وجوی عنوان در MySQL | خودکار، هر شروع |
| `createcachetable` | Django | جدول کش دیتابیسی | خودکار، هر شروع |
| `load_atc_reference` | drugs | گروه‌های ATC سطح ۱ و ۲ | خودکار، هر شروع |
| `seed_website` | website | محتوای شروع سایت (فقط بخش‌های خالی) | خودکار، هر شروع |
| `collectstatic` | Django | فایل‌های استاتیک | خودکار، هر شروع |
| `bootstrap_superuser` | accounts | ساخت مدیر از `DJANGO_SUPERUSER_*` | خودکار فقط در `release.sh` |
| `import_openfda` | drugs | پروفایل بالینی داروها | دستی |
| `apply_atc_supplement` | drugs | کد ATC برای ماده‌های بی‌کد | دستی |
| `clean_profile_boilerplate` | drugs | پاک کردن جمله‌های بی‌فایده از خلاصه‌ها | دستی |
| `fix_profile_text` | drugs | گروه‌های عوارض در خط جدا، و حذف توضیح دربارهٔ متن منبع | دستی |
| `standardize_pipeline_units` | drugs | واحدهای خلاصه‌های فارسی در فایل پایپلاین به‌صورت نماد انگلیسی | دستی |
| `export_openfda_db` / `import_openfda_db` | drugs | فایل‌های قابل‌حمل داروها (برای سرور بدون فایل پایپلاین) | دستی |
| `import_supplements` | supplements | مونوگراف مکمل و گیاه از اسنپ‌شات پایپ‌لاین | دستی، روی لپ‌تاپ |
| `export_supplements_db` / `import_supplements_db` | supplements | فایل‌های قابل‌حمل مکمل و گیاه | دستی |
| `import_calculators` | calculators | ماشین‌حساب‌ها از پایپلاین ترجمه | دستی، روی لپ‌تاپ |
| `import_medscape_articles` | medscape | مقاله‌ها از JSON خام اسکرپر | دستی، روی لپ‌تاپ |
| `export_reference_db` | core | فایل قابل‌حمل ماشین‌حساب، گایدلاین و بیماری | دستی، روی لپ‌تاپ |
| `import_calculators_db` / `import_guidelines_db` / `import_diseases_db` | calculators / medscape | ایمپورت فایل قابل‌حمل | دستی |
| `import_study_content` | quiz | سؤال و نکتهٔ آموزشی از دیتابیس پایپلاین | دستی، روی لپ‌تاپ |
| `export_study_content_db` | quiz | فایل قابل‌حمل سؤال و نکتهٔ آموزشی | دستی، روی لپ‌تاپ |
| `import_study_content_db` | quiz | ایمپورت آن فایل | دستی |
| `build_mcqa_pharm_db` | quiz | ساخت فایل مرجع سؤال‌های فارماکولوژی MedMCQA (کلید از `cop` خام) | دستی، روی لپ‌تاپ |
| `import_mcqa_db` | quiz | ایمپورت فایل مرجع MedMCQA | دستی |
| `migrate_uptodate_to_mysql` | uptodate | کپی UpToDate به MySQL | دستی، روی لپ‌تاپ |
| `build_offline_package` | offline | ساخت بستهٔ آفلاین | دستی، روی لپ‌تاپ |
| `prepare_offline_upload` | offline | ساخت بسته، بررسی خروجی و تولید راهنمای آپلود؛ `--existing` برای بررسی ساخت موجود | دستی، روی لپ‌تاپ؛ آپلود نمی‌کند |
| `offline_bucket_cors` | offline | تنظیم و بررسی CORS باکت | دستی، یک بار |
| `backup_database` | core | بکاپ Postgres | دستی |
| `delete_guest_accounts` | billing | پاک کردن حساب‌های مهمان | دستی |

## دستورهای خودکار هنگام شروع

`backend/docker-start.sh` در هر شروع کانتینر رانفلر این‌ها را به همین ترتیب اجرا می‌کند و اگر یکی شکست بخورد، کانتینر بالا نمی‌آید. همه تکرارپذیرند:

```bash
python manage.py migrate --no-input
python manage.py ensure_uptodate_search_index
python manage.py createcachetable
python manage.py load_atc_reference
python manage.py seed_website
python manage.py collectstatic --no-input
```

`backend/release.sh` (برای میزبان‌هایی که مرحلهٔ release جدا دارند) همین‌ها را به‌علاوهٔ `check --deploy` و `bootstrap_superuser` اجرا می‌کند. دادهٔ محتوایی هیچ‌وقت خودکار وارد نمی‌شود.

- **`load_atc_reference`**
  - **کار:** گروه‌های ATC را از `apps/drugs/atc_reference.py` در `AtcCategory` می‌گذارد. اگر همه موجود باشند کاری نمی‌کند.
  - **گزینه:** `--force` همه را دوباره همگام می‌کند؛ بعد از ویرایش نام‌ها لازم است.
- **`seed_website`**
  - **کار:** منوها، بلوک‌های صفحهٔ اصلی، برگه‌های «دربارهٔ ما»، «تماس»، «قوانین» و «حریم خصوصی»، و لینک وب‌اپ را می‌سازد. فقط بخش خالی را پر می‌کند و ویرایش‌های پنل را بازنویسی نمی‌کند.
  - **گزینه:** `--demo` مطلب و نسخهٔ نمونه هم می‌سازد. **روی سرور اجرا نکنید.**
- **`bootstrap_superuser`**
  - **کار:** مدیر را از `DJANGO_SUPERUSER_USERNAME`، `_EMAIL` و `_PASSWORD` می‌سازد یا به‌روز می‌کند. بدون آن‌ها کاری نمی‌کند.
  - **گزینه‌ها:** `--username`، `--email` و `--password` جای متغیرها را می‌گیرند. رمز را در خط فرمان ننویسید تا در تاریخچهٔ ترمینال نماند.

## داروها

### `import_openfda`

از SQLite پایپلاین openFDA (فقط خواندنی) دو جدول را می‌خواند:
- **`ingredient_clinical_profiles`:** هر ماده با ۱۳ بخش بالینی و خلاصهٔ فارسی و انگلیسی هر کدام. «تداخلات غذایی» (`food_interactions`) در ۲۰۲۶-۱۱ به پایپلاین اضافه شد و برای ۹۳۳ ماده متن دارد. در درسنامه درست بعد از «دوز» می‌آید (`LESSON_SECTION_MAP` در `apps/drugs/serializers.py`).
- **`ingredient_atc_codes`:** منبع پشتیبان کدهای ATC.

ماده‌ها با RXCUI تطبیق داده می‌شوند، پس اجرای دوباره امن است.

```bash
python manage.py import_openfda --dry-run
python manage.py import_openfda
python manage.py import_openfda --only-summaries   # فقط خلاصه‌های fa/en
python manage.py import_openfda --only-names       # فقط نام فارسی ماده‌ها (چند ثانیه)
```

| گزینه | پیش‌فرض | کار |
|---|---|---|
| `--source` | `/home/amir/Documents/openfda/pipeline_v2/pipeline_v2.db` | فایل پایپلاین |
| `--only-summaries` | — | فقط `summary_fa` و `summary_en` بخش‌های موجود، به‌علاوهٔ ساختن بخش فیلدی که بعداً به پایپلاین اضافه شده (مثل `food_interactions`) برای ماده‌هایی که متنش را دارند |
| `--only-names` | — | فقط `name_fa` ماده‌های موجود |
| `--limit` | `0` (همه) | حداکثر تعداد ماده |
| `--dry-run` | — | گزارش و برگرداندن همهٔ تغییرات |

برای ایمپورت مستقیم روی سرور از لپ‌تاپ، رشتهٔ اتصال **خارجی** Postgres رانفلر را بدهید:

```bash
DATABASE_URL="postgresql://<user>:<رمز>@<host خارجی>:<port>/<db>?sslmode=require" \
  .venv/bin/python manage.py import_openfda
```

### انتقال داروها به سرور با فایل قابل‌حمل

سرور فایل پایپلاین openFDA را ندارد. داده‌ای که `import_openfda` روی لپ‌تاپ وارد کرده، با پاک‌سازی‌ها و استانداردسازی واحدها، در چند فایل SQLite جابه‌جا می‌شود: `openfda.part01.db`، `openfda.part02.db` و الی آخر. هیچ فایلی از `--max-mb` بزرگ‌تر نمی‌شود. محتوای فایل‌ها کدهای ATC، داروها، اتصال داروها به ATC و همهٔ بخش‌های پروفایل است (متن برچسب و خلاصه‌های فارسی و انگلیسی).

```bash
# روی لپ‌تاپ
python manage.py export_openfda_db                      # → /home/amir/Documents/pharmenta-reference-data/openfda/

# روی سرور، بعد از رساندن همهٔ بخش‌ها به یک پوشه
python manage.py import_openfda_db --source <پوشه> --dry-run
python manage.py import_openfda_db --source <پوشه>
```

| دستور | گزینه | کار |
|---|---|---|
| `export_openfda_db` | `--out` | پیش‌فرض `/home/amir/Documents/pharmenta-reference-data/openfda` |
| | `--max-mb` | بیشترین حجم هر بخش؛ پیش‌فرض ۲۰۰ |
| `import_openfda_db` | `--source` | پوشهٔ بخش‌ها یا یک بخش؛ پیش‌فرض همان پوشهٔ بالا |
| | `--dry-run` | ایمپورت کامل و برگرداندن |

- **بخش‌ها:** هر بخش جدول `meta` دارد: شناسهٔ خروجی، شمارهٔ بخش، تعداد کل بخش‌ها و تعداد ردیف‌ها. ایمپورت مجموعهٔ ناقص یا بخش‌هایی از دو خروجی متفاوت را رد می‌کند.
- **خروجی دوباره:** بخش‌های خروجی قبلی در پوشه فقط وقتی جایگزین می‌شوند که مجموعهٔ تازه کامل نوشته شده باشد.
- **ایمپورت:** فقط اضافه یا به‌روزرسانی می‌کند و چیزی را پاک نمی‌کند، چون سؤال‌ها و نکته‌های آموزشی مشترکی هر دارو به آن وابسته‌اند. ردیف‌ها با RxCUI و (دارو، بخش) تطبیق داده می‌شوند. بخش‌ها با MD5 مقایسه می‌شوند، پس از دیتابیس مقصد فقط ردیف‌هایی خوانده و نوشته می‌شوند که فرق دارند. کل کار در یک تراکنش است.
- **حجم فعلی:** حدود ۱۲۷ مگابایت، یعنی یک بخش.

### `apply_atc_supplement`

- **کار:** به ماده‌هایی که هیچ کد ATC ندارند، از فهرست تکمیلی `apps/drugs/data/atc_supplement` کد می‌دهد، بدون ایمپورت دوبارهٔ openFDA. کدی را که از منبع آمده عوض نمی‌کند. درس‌نامه‌ها داروهای تازه را فوراً نشان می‌دهند.
- **گزینه:** `--dry-run` فقط گزارش می‌دهد.
- **نکته:** پیام پایانی دستور هنوز به `build_question_bank` اشاره می‌کند. آن دستور حذف شده است؛ سؤال‌ها حالا از `study_content` می‌آیند.

### `clean_profile_boilerplate`

- **کار:** جمله‌های بی‌اطلاعات را از خلاصه‌های فارسی و انگلیسی پاک می‌کند:
  - «حساسیت به اجزای دارو»
  - جمله‌های منفی‌ای که اشتباهی زیر موارد مصرف آمده‌اند
  - جمله‌هایی که فقط می‌گویند چیزی نیست، ذکر یا گزارش نشده، یا بررسی نشده است: «ندارد»، «None.»، «مطالعهٔ رسمی تداخل دارویی انجام نشده است»، «X مادهٔ کنترل‌شده نیست»
- **قاعدهٔ جمله‌های خالی (`apps/drugs/null_statements.py`):** خطی حذف می‌شود که همهٔ کلمه‌هایش عمومی باشند یا نام خود دارو. یک کلمهٔ مشخص، مثل یک گروه بیمار، یک داروی دیگر یا «خطر»، خط را نگه می‌دارد. بخش بارداری و شیردهی از این قاعده مستثناست.
- **گزینه‌ها:** `--dry-run` فقط گزارش می‌دهد. `--pipeline` همین پاک‌سازی را در فایل پایپلاین openFDA هم انجام می‌دهد. بدون آن، `import_openfda --only-summaries` جمله‌های پاک‌شده را از فایل پایپلاین برمی‌گرداند.
- **پشتیبان:** متن قبلی هر خانهٔ تغییرکردهٔ فایل پایپلاین در جدول `boilerplate_backup_<تاریخ>` همان فایل می‌ماند.

### `fix_profile_text`

دو اصلاح در خلاصه‌های فارسی و انگلیسی، به درخواست مالک پروژه در ۲۰۲۶-۱۱-۰۱. قواعد در `apps/drugs/profile_text.py` است:

- **گروه‌های عوارض در خط جدا:** در بخش عوارض جانبی، «شایع:»، «مهم و جدی:» (یا «مهم/جدی:») و «نادر:» هرکدام بولت جدا هستند و در درسنامه پررنگ دیده می‌شوند. در حدود ۵۰ دارو یک گروه بعد از «؛» به بولت قبلی چسبیده بود («…سندرم سروتونین؛ نادر: تشنج…»). فقط گروهی که درست بعد از «؛» یا «;» آمده جدا می‌شود. «نادر:» جاهای دیگر صفت است و دست نمی‌خورد («نارسایی کبدی کلستاتیک نادر:» در هشدارها).
- **حذف توضیح دربارهٔ متن منبع:** جمله‌هایی که دربارهٔ خود متن برچسب‌اند، نه دربارهٔ دارو. نمونه‌ها:
  - جعبهٔ سیاه آزیترومایسین: «فقط به محتوای 600 mg بطری اشاره دارد». متن «جعبهٔ سیاه» برچسبش فقط «محتوای هر بطری 600 mg» بود.
  - بخش سوءمصرف: «این بخش داده‌ای درباره‌ی پتانسیل سوءمصرف ندارد…»
  - بخش دوز: «متن موجود دوز شروع دقیق را در این بخش حفظ نکرده است — به اطلاعات کامل تجویز مراجعه شود.»

  خطی که فقط همین توضیح است حذف می‌شود. جمله یا پرانتزی که وسط خطی با اطلاعات واقعی آمده بریده می‌شود و بقیهٔ خط می‌ماند.
- **دامنه:** الگوها از خواندن همهٔ مواردی که در فایل پایپلاین پیدا شد ساخته شده‌اند. «Pharmacy bulk package» در اشکال دارویی و دوز اطلاعات واقعی است. فقط وقتی حذف می‌شود که تنها متن جعبهٔ سیاه باشد.
- **اجرای ۲۰۲۶-۱۱-۰۱:**
  - ۷۷ بخش در Postgres؛ ۱۰۶ خلاصه در ۷۶ ماده در فایل پایپلاین.
  - جعبهٔ سیاه آزیترومایسین و سفوروکسیم خالی شد. پس نشان «جعبه‌سیاه» در درسنامه‌شان دیگر نمی‌آید.
- **گزینه‌ها:** `--dry-run`؛ `--show` هر تغییر را با متن قبل و بعد چاپ می‌کند؛ `--pipeline` همین اصلاح را در فایل پایپلاین هم انجام می‌دهد. متن قبلی در جدول `textfix_backup_<تاریخ>` همان فایل می‌ماند.
- **اجرای دوباره** امن است و چیزی را دوباره عوض نمی‌کند.

### رساندن تغییرهای داروها به سرور

سرور فایل پایپلاین را ندارد، پس تغییرهای این بخش این‌طور به Postgres سرور می‌رسند:

1. **دیپلوی:** migrationهای `drugs.0007` و `data_quality_center.0005` (فیلد تازهٔ `food_interactions`) با `migrate` در شروع سرور اجرا می‌شوند.
2. **روی لپ‌تاپ:** `export_openfda_db`.
3. **روی سرور:** `import_openfda_db --source <پوشه>` (اول با `--dry-run`). این بخش‌های تداخلات غذایی را می‌سازد و خلاصه‌های اصلاح‌شده را جایگزین می‌کند. ایمپورت فقط ردیف‌هایی را می‌نویسد که فرق دارند.

### واحدهای اندازه‌گیری در متن فارسی

- **قاعده:** واحدها در متن فارسی هم با نماد استاندارد انگلیسی نوشته می‌شوند: «۱۰ میلی‌گرم بر کیلوگرم در روز» ← «۱۰ mg/kg/day»، «میلی‌لیتر در دقیقه بر ۱٫۷۳ متر مربع» ← «mL/min/1.73 m²». عددی که واحد اندازه‌اش را می‌گیرد، همراه بازه یا فهرستش، با رقم لاتین نوشته می‌شود: «۲۵ تا ۵۰ میلی‌گرم» ← «25 تا 50 mg». بقیهٔ جمله و عددهای دیگر عوض نمی‌شوند. مدت‌ها («۷ روز»، «هر ۸ ساعت») فارسی می‌مانند.
- **کجا:** قواعد در `apps/core/units_fa.py` است. `import_openfda` و هر دو ایمپورتر ماشین‌حساب آن را روی متن فارسی اجرا می‌کنند. migrationهای `drugs.0006` و `calculators.0007` داده‌های موجود را تبدیل کرده‌اند.
- **`standardize_pipeline_units`:** همین تبدیل را در خود فایل پایپلاین openFDA انجام می‌دهد (`--source`، `--dry-run`). متن قبلی هر خانه در جدول `units_fa_backup_<تاریخ>` همان فایل می‌ماند. بعد از هر تغییری در فایل پایپلاین، `import_openfda --only-summaries` را اجرا کنید تا به Postgres برسد.

## مکمل‌نامه و گیاه‌نامه

مونوگراف‌های مکمل و گیاه از اسنپ‌شات پایپ‌لاین `supplements_herbal.db` می‌آیند: یک ردیف برای هر ماده (`supplement`، `herbal` یا `other`)، متن فارسی هر مونوگراف در جدول `supp_monograph_fa`، و محصولات ایرانی که به هر ماده برچسب خورده‌اند. اپ از این فایل نمی‌خواند؛ فقط این دستورها آن را می‌خوانند و داده در Postgres می‌نشیند.

### `import_supplements`

```bash
python manage.py import_supplements --dry-run
python manage.py import_supplements
python manage.py import_supplements --source <مسیر اسنپ‌شات>
```

| گزینه | پیش‌فرض | کار |
|---|---|---|
| `--source` | `SUPPLEMENTS_DB_PATH` از `.env` | فایل اسنپ‌شات |
| `--limit` | `0` (همه) | حداکثر تعداد ماده |
| `--dry-run` | — | گزارش و برگرداندن همهٔ تغییرات |

- **همهٔ ۳۸۴ مونوگراف وارد می‌شوند**، از جمله ۹۸ مونوگرافِ مواد جانبی (۷۶ مادهٔ جانبی، ۱۲ طعم‌دهنده، ۱۰ روغن حامل). آن‌ها با `store = excipient` ذخیره می‌شوند و در دو قفسهٔ اپ دیده نمی‌شوند. تنها ماده‌ای که وارد نمی‌شود «واژه بازاریابی» (id 347) است، چون اصلاً ردیف مونوگراف ندارد.
- **دستهٔ گیاهان:** در اسنپ‌شات همهٔ گیاهان یک دستهٔ `botanical` دارند، پس قفسهٔ هر گیاه از کاربردهای خودش در `apps/supplements/categories.py` استخراج و همان‌جا ذخیره می‌شود؛ هر درخواست دوباره حسابش نمی‌کند.
- **بایت NUL و برچسب تکراری:** متن اسنپ‌شات یک بایت NUL دارد (Postgres نمی‌پذیرد) و بعضی برچسب‌های محصول تکراری‌اند؛ هر دو در ایمپورت پاک می‌شوند.
- **اجرای دوباره:** کل مجموعه جایگزین می‌شود. این داده کاملاً از اسنپ‌شات مشتق شده و چیز دیگری در دیتابیس به آن وابسته نیست.

### انتقال مکمل و گیاه به سرور با فایل قابل‌حمل

```bash
# روی لپ‌تاپ
python manage.py export_supplements_db                 # → /home/amir/Documents/pharmenta-reference-data/supplements/

# روی سرور، بعد از رساندن همهٔ بخش‌ها به یک پوشه
python manage.py import_supplements_db --source <پوشه> --dry-run
python manage.py import_supplements_db --source <پوشه>
```

| دستور | گزینه | کار |
|---|---|---|
| `export_supplements_db` | `--out` | پیش‌فرض `/home/amir/Documents/pharmenta-reference-data/supplements` |
| | `--max-mb` | بیشترین حجم هر بخش؛ پیش‌فرض ۲۰۰ |
| `import_supplements_db` | `--source` | پوشهٔ بخش‌ها یا یک بخش؛ پیش‌فرض همان پوشهٔ بالا |
| | `--dry-run` | ایمپورت کامل و برگرداندن |

- **کلید ردیف‌ها شناسهٔ خود اسنپ‌شات است، نه id پستگرس:** پس آدرس مونوگراف‌ها در اپ بعد از انتقال هم همان می‌ماند.
- **حجم فعلی:** حدود ۱۵ مگابایت، یعنی یک بخش (۳۸۴ ماده، ۳۰٬۳۱۴ محصول، ۳۵٬۴۴۶ برچسب، ۶٬۱۴۴ بخش متن).
- **ایمپورت کل مجموعه را جایگزین می‌کند** (برخلاف داروها که فقط اضافه/به‌روزرسانی می‌کند)، چون چیزی مثل سؤال و پیشرفت به این ردیف‌ها وابسته نیست.
- **حالت خالی:** تا وقتی این دستور اجرا نشده، دو اندپوینت مکمل و گیاه ۵۰۳ می‌دهند، نه فهرست خالی.


## ماشین‌حساب، گایدلاین و بیماری

### ایمپورت از منبع خام (روی لپ‌تاپ)

- **`import_calculators`**
  - **کار:** ماشین‌حساب‌های دوزبانه را از SQLite پایپلاین ترجمه وارد می‌کند. دسته‌ها و برچسب‌ها با `external_id` و ماشین‌حساب‌ها با `uid` تطبیق داده می‌شوند.
  - **گزینه‌ها:** `--source`، `--limit`، `--dry-run`.
  - **نکته:** پیش‌فرض `--source` فایل `backend/data/calculators_all.sqlite` است، ولی فایل موجود `calculators.sqlite` نام دارد؛ مسیر را صریح بدهید.
- **`import_medscape_articles`**
  - **ورودی:**
    - بیماری‌ها: `<dir>/{medicine,pediatrics,surgery}/<specialty>.json`.
    - گایدلاین‌ها: `<dir>/*.json`؛ تخصص از نام فایل گرفته می‌شود.
  - **پاک‌سازی:** کدهای تبلیغاتی و شماره‌های ارجاع بی‌لینک پاک می‌شوند. هر تصویر یک بار در `ArticleImage` ذخیره می‌شود.
  - **گزینه‌ها:**

    | گزینه | پیش‌فرض |
    |---|---|
    | `--diseases-dir` | `/home/amir/Documents/Medscape/Diseases & Conditions` |
    | `--guidelines-dir` | `/home/amir/Documents/Medscape/guidlines` |
    | `--disease-images-dir` | `/home/amir/Documents/Medscape/emedicine_images` |
    | `--guideline-images-dir` | `/home/amir/Documents/Medscape/guideline_images` |
    | `--limit` | `0`؛ حداکثر مقاله از هر فایل |
    | `--dry-run` | — |

### انتقال بین دو دیتابیس با فایل قابل‌حمل

هر مجموعه در یک فایل SQLite مستقل (با تصویرها) جابه‌جا می‌شود. هر فایل جدول `meta` دارد (نام مجموعه، نسخهٔ قالب، تعداد ردیف). ایمپورت، فایل اشتباه یا ناقص را پیش از نوشتن رد می‌کند.

```bash
# روی لپ‌تاپ
python manage.py export_reference_db --out ~/Documents/pharmenta-reference-data
python manage.py export_reference_db --out ~/Documents/pharmenta-reference-data --only diseases

# روی مقصد (بعد از رساندن فایل)
python manage.py import_diseases_db    --source <مسیر>/diseases.db --dry-run
python manage.py import_diseases_db    --source <مسیر>/diseases.db
python manage.py import_guidelines_db  --source <مسیر>/guidelines.db
python manage.py import_calculators_db --source <مسیر>/calculators.db
```

| دستور | گزینه | کار |
|---|---|---|
| `export_reference_db` | `--out` (پیش‌فرض `reference-data`) | پوشهٔ خروجی |
| | `--only` | فقط `calculators`، `guidelines` یا `diseases`؛ تکرارپذیر |
| `import_*_db` | `--source` (الزامی) | فایل `.db` |
| | `--dry-run` | ایمپورت کامل و برگرداندن |
| | `--prune` | ردیف‌هایی از این مجموعه را که در فایل نیستند **پاک می‌کند** |

- **نوشتن امن خروجی:** فایل خروجی اول با پسوند `.partial` نوشته می‌شود و فقط وقتی کامل شد نام اصلی می‌گیرد.
- **تراکنش و تکرار:** هر ایمپورت در یک تراکنش است و اجرای دوباره امن است.
- **حجم تقریبی فایل‌ها:** `calculators.db` حدود ۷ مگ، `guidelines.db` حدود ۱۶۰ مگ، `diseases.db` حدود ۲۹۰ مگ.

## سؤال‌ها و نکته‌های آموزشی مشترک (study_content)

بخش فلش‌کارت اپ حذف شده است؛ این نکته‌ها محتوای منبعِ بدون دادهٔ کاربر هستند. مدل فعال `quiz.StudyFact` است. نام فیزیکی جدول `flashcards_flashcardfact`، جدول SQLite قابل‌حمل `flashcard_fact` و نام جدول‌های ورودی پایپلاین برای سازگاری فایل‌های موجود حفظ شده‌اند. سوابق کاربر در این خروجی‌ها نیستند.

محتوا را مدل‌های زبانی از متن پروفایل خود هر دارو می‌سازند و یک مدل دوم بررسی می‌کند. پایپلاین بیرون از این مخزن است: `/home/amir/Documents/openfda/study_content/` (با `schema.sql` و `README.md`).

قواعد محتوا:
- **سؤال:**
  - فقط از متن پروفایل خود دارو ساخته می‌شود.
  - دوزبانه است، چهار گزینه و یک پاسخ درست دارد.
  - توضیح و نقل‌قول مستند دارد و نقل‌قول با متن منبع تطبیق داده می‌شود.
- **نکتهٔ آموزشی مشترک (`quiz.StudyFact`):**
  - تلگرافی است: ۲ تا ۶ عبارت و هر عبارت حداکثر ۸ کلمه.
  - فقط این موضوع‌ها را پوشش می‌دهد: موارد مصرف، عوارض شایع و جدی خاص همان دارو، تداخل‌ها و هشدارهای مهم (با منع مصرف مطلق)، هشدار جعبه‌ای، و مکانیسم به‌اختصار.

مسیر از پایپلاین تا سرور:

```bash
# ۱) روی لپ‌تاپ: پایپلاین ← فارمنتای محلی
python manage.py import_study_content --dry-run
python manage.py import_study_content
#    یا از پوشهٔ پایپلاین: python3 10_import_to_pharmenta.py [--dry-run] [--statuses verified,approved] [--export]

# ۲) روی لپ‌تاپ: فایل قابل‌حمل و آپلود آن روی باکت
python manage.py export_study_content_db --upload
#    → /home/amir/Documents/pharmenta-reference-data/study_content.db
#    → uploaded: s3://<OFFLINE_S3_BUCKET>/reference/study_content.db
#    بدون --upload فقط فایل محلی ساخته می‌شود و باید خودتان روی دیسک سرویس بگذارید.

# ۳) روی سرور (کنسول سرویس بک‌اند): اول آزمایش، بعد ایمپورت واقعی
python manage.py import_study_content_db --source s3://<bucket>/reference/study_content.db --reset --dry-run
python manage.py import_study_content_db --source s3://<bucket>/reference/study_content.db --reset
#    فایلی که روی دیسک سرویس گذاشته‌اید هم می‌شود: --source /data/study_content.db
```

`--reset` همان «حذف سوالات قدیمی، بعد ایمپورت» است: همهٔ `BankQuestion`های بانک
(هر سؤالی، از هر بیلد قبلی) داخل همان تراکنش ایمپورت پاک می‌شوند و بعد سؤال‌های
فایل نوشته می‌شوند؛ اگر ایمپورت شکست بخورد، حذف هم برمی‌گردد و بانک قبلی سالم
می‌ماند. نکته‌های آموزشی (`StudyFact`) را `--reset` پاک نمی‌کند؛ فقط آن گروه‌هایی
که فایل واقعاً برایشان داده دارد جایگزین می‌شوند — پس فایلی که فلش‌کارت ندارد
فلش‌کارت‌های سرور را از بین نمی‌برد.

| دستور | گزینه | کار |
|---|---|---|
| `import_study_content` | `--source` | پیش‌فرض `/home/amir/Documents/openfda/study_content/study_content.db` |
| | `--statuses` | وضعیت‌های واردشونده؛ پیش‌فرض `draft,verified,approved` |
| | `--dry-run` | — |
| | `--replace-facts` | نکته‌های آموزشی فعلی را هم پاک می‌کند (پیش‌فرض: وقتی فایل فلش‌کارت ندارد، دست‌نخورده می‌مانند) |
| `export_study_content_db` | `--out` | پیش‌فرض `/home/amir/Documents/pharmenta-reference-data` |
| | `--upload` | آپلود روی باکت `OFFLINE_S3_*` زیر `reference/` و چاپ نشانی `s3://` |
| `import_study_content_db` | `--source` (الزامی؛ مسیر محلی یا `s3://bucket/key`)، `--dry-run`، `--prune`، `--reset` | — |

**تفاوت رفتار:**
- **`import_study_content`:** جدول سؤال را **کاملاً جایگزین** می‌کند؛ نکته‌های آموزشی را فقط وقتی جایگزین می‌کند که فایل فلش‌کارت داشته باشد (یا `--replace-facts`).
- **`import_study_content_db`:** اضافه یا به‌روزرسانی می‌کند؛ سؤال‌ها با شناسهٔ پایپلاین و نکته‌های آموزشی به‌صورت گروه «دارو، بخش، زبان».
  - داروها با RxCUI تطبیق داده می‌شوند. داروی ناموجود روی سرور رد و گزارش می‌شود.
  - `--reset` بانک سؤال سرور را پیش از نوشتن خالی می‌کند؛ بدون آن سؤال‌های بیلد قبلی که شناسه‌شان در فایل نیست باقی می‌مانند (یا با `--prune` حذف می‌شوند).
  - کل کار در یک تراکنش است.

### سؤال‌های فارماکولوژی MedMCQA

منبع، `/home/amir/Documents/mcqa` است: `questions.db` (متن و گزینه‌ها)، `translations.db` (ترجمهٔ فارسی) و `medmcqa/raw/{train,dev}.json` (کلید `cop` و توضیح). کلید پاسخ **فقط** از `cop` خوانده می‌شود، چون ستون `correct` در `questions.db` یک گزینه جابه‌جا ذخیره شده است.

```bash
# روی لپ‌تاپ
python manage.py build_mcqa_pharm_db --upload
# → /home/amir/Documents/pharmenta-reference-data/mcqa_pharm.db

# روی سرور
python manage.py import_mcqa_db --source s3://<bucket>/reference/mcqa_pharm.db --dry-run
python manage.py import_mcqa_db --source s3://<bucket>/reference/mcqa_pharm.db --prune
```

`import_mcqa_db` سؤال‌ها را با `uid` اضافه/به‌روز می‌کند و در یک تراکنش اجرا می‌شود؛ `--prune` ردیف‌های غایب را پاک می‌کند. جزئیات و اعداد در [سند ۵۴](54-mcqa-pharmacology-exam.fa.md).

## UpToDate

برای سرچ هوشمند، فاز یک یک ایندکس مشتق‌شدهٔ نسخه‌دار از بخش‌ها و بندها در PostgreSQL ایجاد می‌کند. snapshot اصلی همچنان SQLite یا mirror MySQL است و مسیر معمول جست‌وجو از آن استفاده می‌کند. پس از migration، `build_reference_index` باید در همان محیط هدف اجرا شود؛ دستور خودکار startup نیست. [ساخت، ادامه و تطبیق ایندکس آماده](27-smart-search-preprocessing.fa.md). migration دوم روی همین بندها GIN واژگانی می‌سازد و به استخراج دوبارهٔ نسل آماده نیاز ندارد؛ [فاز دو](28-smart-search-lexical.fa.md).

### `migrate_uptodate_to_mysql`

نسخهٔ SQLite محلی را به MySQL که `UPTODATE_MYSQL_URL` نشان می‌دهد کپی می‌کند. یک بار بعد از ساخت MySQL، و دوباره هر بار که نسخهٔ محلی به‌روز شد اجرا می‌شود. پیشرفت هر جدول در یک فایل JSON نگه داشته می‌شود؛ اگر ارتباط قطع شد، همان دستور را دوباره اجرا کنید.

```bash
UPTODATE_MYSQL_URL="mysql://<user>:<رمز>@<host>:<port>/<db>" \
  .venv/bin/python manage.py migrate_uptodate_to_mysql
python manage.py migrate_uptodate_to_mysql --tables content,toc
python manage.py migrate_uptodate_to_mysql --reset --tables fts
```

| گزینه | پیش‌فرض | کار |
|---|---|---|
| `--tables` | همه | زیرمجموعه‌ای از `content`، `toc`، `fts`، `images`، `thumbs`، `abstracts`، `search_topic`، `search_query`، `search_query_topic` |
| `--checkpoint-file` | `~/.uptodate_mysql_migration_checkpoint.json` | فایل پیشرفت |
| `--reset` | — | پیشرفت جدول‌های انتخاب‌شده را صفر می‌کند. جدول‌های `fts` و `search_query` کلید طبیعی ندارند؛ فقط وقتی ریست کنید که همان جدول‌ها را در MySQL هم خالی کرده باشید، وگرنه ردیف تکراری ساخته می‌شود |

### `ensure_uptodate_search_index`

- **کار:** ایندکس FULLTEXT روی `title` را در MySQL می‌سازد، فقط اگر نباشد. داده یا ایندکس موجود را پاک نمی‌کند.
- **وضعیت:** جست‌وجوی UpToDate از اکتبر ۲۰۲۶ عنوان‌ها را در حافظه جست‌وجو می‌کند و دیگر از این ایندکس استفاده نمی‌کند. دستور بی‌خطر است و هنوز اجرا می‌شود؛ می‌شود بعداً حذفش کرد.
- **SQLite:** بی‌کار است.
- **اجرای خودکار:** در هر شروع کانتینر اجرا می‌شود.
- **اولین اجرا روی MySQL:** ممکن است طول بکشد. کاربر MySQL باید دسترسی `ALTER` داشته باشد.

## Lexicomp

Lexicomp وارد هیچ دیتابیسی نمی‌شود. برای به‌روز کردن نسخهٔ سرور، `interact.db` و `info.json` تازه را در پوشه‌ای که `LEXICOMP_DB_DIR` سرویس بک‌اند نشان می‌دهد جایگزین کنید و سرویس را ری‌استارت کنید. بعد از به‌روز کردن Lexicomp یا UpToDate، بستهٔ آفلاین تازه هم بسازید (پایین‌تر).

## بستهٔ آفلاین UpToDate و Lexicomp

اپ (اندروید، iOS و وب) می‌تواند UpToDate و Lexicomp را دانلود کند و بدون اینترنت بخواند. بسته‌ها روی لپ‌تاپ از همان فایل‌های SQLite ساخته و دستی در Object Storage رانفلر آپلود می‌شوند.

### پیش‌نیاز

در `backend/.env` لپ‌تاپ:
- **`OFFLINE_PACKAGE_SECRET`:** **دقیقاً همان مقداری که روی سرور است.** اگر فرق کند، دانلود تمام می‌شود ولی بسته باز نمی‌شود. این مقدار بعد از انتشار اولین بسته هرگز عوض نشود؛ عوض کردنش همهٔ بسته‌های دانلودشده را بی‌استفاده می‌کند.
- **`OFFLINE_S3_*`:** فقط برای `offline_bucket_cors` لازم است.

برای ساخت مقدار تازهٔ `OFFLINE_PACKAGE_SECRET` (فقط یک بار، پیش از اولین انتشار)، این را در ترمینال خودتان اجرا کنید و خروجی را در `.env` لپ‌تاپ و env رانفلر بگذارید:

```bash
.venv/bin/python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### ساخت و آماده‌سازی برای آپلود

دستور پیشنهادی از پوشهٔ `backend`:

```bash
.venv/bin/python manage.py prepare_offline_upload uptodate --out ~/offline-packages --source /home/amir/Documents/UpToDate
.venv/bin/python manage.py prepare_offline_upload lexicomp --out ~/offline-packages
```

این دستور ابتدا `build_offline_package` را اجرا می‌کند، سپس اندازه و SHA-256 و MD5 همهٔ قطعه‌ها، تطابق دو manifest، باز شدن index و وجود نگاشت مفهومی UpToDate را بررسی می‌کند. فایل `<out>/<dataset>/UPLOAD.fa.md` مسیر دقیق فایل‌ها و ترتیب آپلود را می‌دهد؛ هیچ آپلودی انجام نمی‌شود. بررسی شامل احراز اصالت تک‌تک رکوردهای مقاله نیست.

برای تأیید دوبارهٔ خروجی موجود، بدون ساخت و تغییر build:

```bash
.venv/bin/python manage.py prepare_offline_upload uptodate --out ~/offline-packages --existing
```

گزینه‌های `--source` و `--part-size-mb` مربوط به ساخت تازه‌اند؛ `--existing` از `latest.json` محلی می‌خواند. بستهٔ قدیمی UpToDate که نگاشت مفهومی ندارد رد می‌شود و باید از snapshot حاوی `search.db` دوباره ساخته شود. مقدار راز ساخت باید با سرور همان باشد.

دستور سطح پایین برای فقط ساخت بسته همچنان قابل استفاده است:

```bash
.venv/bin/python manage.py build_offline_package uptodate --out ~/offline-packages
.venv/bin/python manage.py build_offline_package lexicomp --out ~/offline-packages
```

| گزینه | کار |
|---|---|
| `uptodate` یا `lexicomp` | کدام بسته |
| `--out` (الزامی) | پوشهٔ خروجی |
| `--source` | پوشهٔ SQLite؛ پیش‌فرض `UPTODATE_DB_DIR` / `LEXICOMP_DB_DIR` |
| `--part-size-mb` | اندازهٔ هر قطعه؛ پیش‌فرض ۱۰۰ |

- **زمان و حجم:** UpToDate حدود ۴ دقیقه طول می‌کشد (حدود ۱ گیگ در ۱۱ قطعه). Lexicomp چند ثانیه (حدود ۱۴ مگ در ۱ قطعه).
- **بررسی خودکار:** دستور در پایان بسته را با کلید خودش باز می‌کند تا از سالم بودنش مطمئن شود.

ساختار خروجی:

```
~/offline-packages/
  uptodate/
    latest.json
    uptodate-1-20261105-11f5a4/  part-000.bin … part-010.bin, manifest.json
  lexicomp/
    latest.json
    lexicomp-202606-20261023-067e6e/  part-000.bin, manifest.json
```

بسته‌های تازهٔ UpToDate از ۵ نوامبر ۲۰۲۶، `search_schema: 1` و دادهٔ جست‌وجوی مفهومی را داخل index دارند. برای استفاده از الگوریتم جدید، انتشار کلاینت به‌روز هم لازم است. دستور با مسیر منبع صریح در [10-commands.md](10-commands.md) و مشخصات ساخت تأییدشده در [گزارش بسته](search/offline-package-2026-11-05.fa.md) آمده است.

### آپلود

ساختار پوشه‌ها را عیناً در باکت `pharmenta-dl` نگه دارید (اگر `OFFLINE_S3_PREFIX` دارید، زیر همان پیشوند):

1. اول پوشهٔ نسخه را آپلود کنید: `uptodate/<build>/` با همهٔ `part-*.bin`ها و `manifest.json`.
2. **آخر از همه** `uptodate/latest.json` را آپلود کنید و نسخهٔ قبلی را جایگزین کنید. اپ هر نسخه‌ای که `latest.json` بگوید دانلود می‌کند؛ اگر این فایل پیش از قطعه‌ها برسد، دانلود کاربران خطا می‌دهد.
3. سرور `latest.json` را ۵ دقیقه کش می‌کند. بعد از آن، نسخهٔ جدید در اپ با نقطهٔ «نسخهٔ جدید» روی دکمهٔ دانلود دیده می‌شود.
4. پوشهٔ نسخهٔ قبلی را چند روز نگه دارید تا دانلودهای نیمه‌کاره تمام شوند، بعد پاکش کنید.
5. همین کار را برای `lexicomp/` تکرار کنید.

### CORS و بررسی باکت

باکت باید **خصوصی** باشد. نسخهٔ وب برای دانلود از باکت به CORS نیاز دارد: `GET` و `HEAD` از `https://app.pharmenta.ir`، با هدر `Range`، و expose کردن `Content-Length`، `Content-Range` و `Accept-Ranges`. پنل رانفلر برای CORS گزینه‌ای ندارد؛ این دستور آن را از راه API خود S3 می‌گذارد و مثل مرورگر امتحان می‌کند:

```bash
.venv/bin/python manage.py offline_bucket_cors            # تنظیم و بررسی (یک بار)
.venv/bin/python manage.py offline_bucket_cors --show     # فقط بررسی
```

خروجی سالم:

```
OK   Preflight from https://app.pharmenta.ir: HTTP 200, allow-origin=https://app.pharmenta.ir
OK   Signed download from https://app.pharmenta.ir: HTTP 206, allow-origin=https://app.pharmenta.ir
The bucket is private (unsigned download: HTTP 403).
```

| گزینه | کار |
|---|---|
| `--origin` | مبدأ مجاز؛ تکرارپذیر؛ پیش‌فرض `https://app.pharmenta.ir` |
| `--show` | فقط قانون فعلی را نشان می‌دهد و بررسی می‌کند |

### بررسی کامل بودن آپلود

این دستور فقط می‌خواند. برای هر بسته نشان می‌دهد همهٔ قطعه‌های نسخهٔ فعلی در باکت هستند و حجمشان درست است:

```bash
.venv/bin/python manage.py shell -c "
from django.conf import settings as s
from apps.offline import storage
c = storage._s3()
for ds in ('uptodate', 'lexicomp'):
    m = storage.latest_manifest(ds)
    if not m: print(ds, 'latest.json not found'); continue
    bad = [f['name'] for f in m['files']
           if c.head_object(Bucket=s.OFFLINE_S3_BUCKET, Key=storage._prefix()+ds+'/'+m['build']+'/'+f['name'])['ContentLength'] != f['size']]
    print(ds, m['build'], 'OK' if not bad else bad)
"
```

## انتقال کامل دیتابیس به رانفلر

برای اولین انتقال دیتابیس لپ‌تاپ به Postgres رانفلر، اسکریپت‌هایی در `backend/exports/` ساخته شده بود. این پوشه در گیت نیست و ممکن است روی لپ‌تاپ نباشد. همهٔ اسکریپت‌ها رمز دیتابیس را خودشان می‌پرسند؛ آن را در فایل یا خط فرمان ننویسید.

| فایل | کار |
|---|---|
| `transfer_to_runflare.py` | کپی تکه‌تکه و قابل ادامهٔ کل دیتابیس: ساختار، داده (INSERT دسته‌ای، چون COPY از پروکسی رانفلر رد نمی‌شود)، ایندکس‌ها و کلیدها، و مقایسهٔ تعداد ردیف. بعد از قطع ارتباط دوباره اجرا شود. `--target-url` مقصد دیگری می‌دهد؛ اندازهٔ تکه با `XFER_CHUNK_BYTES` |
| `restore_to_runflare.sh` | بازگردانی `pharmexa_full.dump` با `pg_restore` و نمایش تعداد ردیف جدول‌های اصلی |
| `reset_runflare_db.sh` | **همهٔ** جدول‌های دیتابیس رانفلر را پاک می‌کند؛ فقط با تایپ `YES`. برگشت‌ناپذیر |

راه دیگر بدون اسکریپت: بکاپ با `backup_database` و بازگردانی با `pg_restore` ([09-operations.md](09-operations.md#بکاپ-و-بازیابی)).

برای به‌روز کردن فقط داروها، انتقال کامل لازم نیست: `export_openfda_db` و `import_openfda_db` ([بالا](#انتقال-داروها-به-سرور-با-فایل-قابل‌حمل)).

## حساب‌ها

- **`delete_guest_accounts`:** همهٔ حساب‌های مهمان و پیشرفتشان را پاک می‌کند. تا وقتی دسترسی مهمان در کنسول روشن است اجرا نمی‌شود.
- **خروجی کاربران:** در کنسول فروش (`/manage/sales/users/`) دکمهٔ خروجی، کاربران را با همان فیلتر فعلی در `pharmenta-users-YYYYMMDD.csv` می‌دهد.
- **خروجی خبرنامه:** در پنل سایت (`/manage/site/subscribers/`) دکمهٔ خروجی، فهرست مشترکان خبرنامه را می‌دهد.


## فرمول و ساختار شیمیایی دارو

فرمان `python manage.py import_pubchem --workers 4` نامزدهای PubChem را برای مواد فاقد اطلاعات شیمیایی دریافت می‌کند و پس از اعتبارسنجی، دادهٔ معتبر را پیش‌فرض نمایش می‌دهد؛ وضعیت بازبینی را خودکار تأیید نمی‌کند. `--rxcui` تکرارپذیر و `--limit` قابل استفاده‌اند. رکوردهای موجود حفظ می‌شوند؛ export/import مرجع OpenFDA فعلاً این داده‌ها را منتقل نمی‌کند. راهنمای کامل در [سند ۲۱](21-drug-chemistry.fa.md).
