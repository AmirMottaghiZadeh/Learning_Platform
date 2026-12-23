# ۶. پیکربندی و متغیرهای محیطی

همهٔ تنظیمات قابل‌تغییر بک‌اند از متغیر محیطی خوانده می‌شوند (`decouple.config()` در `backend/config/settings/`). روی لپ‌تاپ مقدارها در `backend/.env` و روی سرور در بخش env سرویس بک‌اند در رانفلر گذاشته می‌شوند. الگوی کامل `.env` در `backend/.env.example` است.

راهنمای ستون‌ها:
- **پیش‌فرض:** مقداری که کد بدون متغیر برمی‌دارد.
- **رانفلر:** مقداری که سرویس بک‌اند production باید داشته باشد. «—» یعنی پیش‌فرض درست است و لازم نیست تنظیم شود. «راز» یعنی مقدار محرمانه است و فقط در env رانفلر و `.env` لپ‌تاپ نوشته می‌شود.

> بعد از تغییر هر متغیر در رانفلر، سرویس بک‌اند را ری‌استارت کنید. متغیرها فقط هنگام شروع پروسه خوانده می‌شوند.

## پایهٔ Django

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `manage.py`: `config.settings.local`؛ `wsgi.py`: `config.settings.production` | `config.settings.production` (در `Dockerfile` گذاشته شده) | ماژول تنظیمات. فقط از محیط شِل خوانده می‌شود، نه از `.env` |
| `SECRET_KEY` | `dev-secret` | **راز**؛ ≥۵۰ کاراکتر، ≥۱۲ کاراکتر متمایز | امضای نشست‌ها، توکن‌ها و هش IP آمار سایت. **عوضش نکنید**: آمار بازدیدکنندهٔ یکتا از نو شروع می‌شود |
| `DEBUG` | `False` | — (production همیشه `False`) | |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | `api.pharmenta.ir,localhost,127.0.0.1` به‌علاوهٔ دامنهٔ پیش‌فرض رانفلر | هاست‌های مجاز. هاست‌های `SITE_HOSTS` و `www.` آن‌ها خودکار اضافه می‌شوند |
| `ENVIRONMENT` | `local` | `production` | در پاسخ `/health/` و پیشوند کلید کش |
| `APP_VERSION` | `0.1.0` | اختیاری | در پاسخ `/health/` |
| `RELEASE_SHA` | `local` | اختیاری (شناسهٔ کامیت) | در پاسخ `/health/` |
| `LOG_LEVEL` | `INFO` | — | سطح لاگ |
| `LOG_FORMAT` | `plain` | — (production همیشه `json`) | `plain` یا `json` |

## دیتابیس، کش و آمادگی

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `DATABASE_URL` | `postgresql://postgres:postgres@127.0.0.1:5432/pharmexa` | **راز**؛ رشتهٔ اتصال **داخلی** Postgres رانفلر | دیتابیس اصلی |
| `REDIS_URL` | خالی | خالی (رانفلر Redis ندارد) | اگر تنظیم شود، کش، throttle و صف Celery از آن استفاده می‌کنند |
| `CACHE_URL` | `REDIS_URL` | خالی | |
| `CACHE_BACKEND` | Redis اگر `CACHE_URL` باشد، وگرنه `LocMemCache` | `django.core.cache.backends.db.DatabaseCache` | production کش داخل حافظهٔ پروسه را رد می‌کند |
| `CACHE_LOCATION` | `pharmexa-default-cache` | `pharmexa_cache` | نام جدول کش (با `createcachetable` ساخته می‌شود) |
| `CACHE_KEY_PREFIX` | `pharmexa:<ENVIRONMENT>` | — | |
| `CACHE_VERSION` | `1` | — | |
| `CACHE_DEFAULT_TIMEOUT` | `300` | — | ثانیه |
| `THROTTLE_CACHE_URL` | `CACHE_URL` | خالی | کش جدای شمارنده‌های throttle (Redis) |
| `READINESS_REQUIRE_CACHE` | base: اگر `CACHE_URL` باشد؛ production: `True` | — | `/ready/` بدون کش سالم 503 بدهد |
| `READINESS_REQUIRE_BROKER` | base: `False`؛ production: برعکسِ `CELERY_RUN_TASKS_IN_REQUEST` | — | `/ready/` بدون صف سالم 503 بدهد |

## کار پس‌زمینه (Celery)

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `CELERY_RUN_TASKS_IN_REQUEST` | `False` (فقط production می‌خواند) | `True` | کار را داخل همان درخواست اجرا می‌کند؛ بدون صف و worker |
| `ASYNC_EMAIL_ENABLED` | `True` | `False` | ایمیل بازیابی رمز از صف فرستاده شود یا مستقیم |
| `CELERY_BROKER_URL` | `REDIS_URL` یا `memory://` | خالی | |
| `CELERY_RESULT_BACKEND` | خالی | — | |
| `CELERY_TASK_ALWAYS_EAGER` | `True` اگر صف نباشد | تنظیم نکنید | `CELERY_RUN_TASKS_IN_REQUEST` خودش آن را روشن می‌کند |
| `CELERY_TASK_EAGER_PROPAGATES` | `False` | — | |
| `CELERY_WORKER_PREFETCH_MULTIPLIER` / `CELERY_WORKER_MAX_TASKS_PER_CHILD` | `1` / `500` | — | فقط با worker |
| `CELERY_TASK_SOFT_TIME_LIMIT` / `CELERY_TASK_TIME_LIMIT` | `120` / `180` | — | ثانیه |
| `CELERY_BROKER_VISIBILITY_TIMEOUT` | ۴ برابر `CELERY_TASK_TIME_LIMIT` | — | |
| `CELERY_TASK_MAX_RETRIES` / `CELERY_TASK_RETRY_BACKOFF_SECONDS` / `CELERY_TASK_RETRY_BACKOFF_MAX_SECONDS` | `5` / `5` / `600` | — | |

## HTTPS، CORS و CSRF

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `SECURE_SSL_REDIRECT` | production: `True`؛ ولی `Dockerfile` آن را `False` می‌گذارد | فعلاً — (`False` از ایمیج) | هدایت http به https. اگر روشن شد، مطمئن شوید health check رانفلر روی https است |
| `SECURE_HSTS_SECONDS` | production: `31536000`؛ `Dockerfile`: `0` | — | |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` / `SECURE_HSTS_PRELOAD` | `True` / `True` | — | فقط وقتی `SECURE_HSTS_SECONDS` بزرگ‌تر از صفر است اثر دارند |
| `CORS_ALLOWED_ORIGINS` | خالی | `https://app.pharmenta.ir` | مبدأهای مجاز وب‌اپ؛ بدون اسلش آخر |
| `CORS_ALLOW_CREDENTIALS` | `False` | — | |
| `CSRF_TRUSTED_ORIGINS` | خالی | `https://app.pharmenta.ir,https://api.pharmenta.ir` | `https://` هاست‌های سایت خودکار اضافه می‌شود |

## حساب و احراز هویت

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `AUTH_ACCESS_TOKEN_TTL_MINUTES` | `15` | — | عمر توکن دسترسی |
| `AUTH_REFRESH_TOKEN_TTL_DAYS` | `30` | — | عمر توکن تمدید |
| `AUTH_MAX_ACTIVE_SESSIONS` | `2` | — | سقف دستگاه فعال؛ حداکثر مؤثر ۲؛ ورود تازه قدیمی‌ترین نشست را خودکار جایگزین می‌کند |
| `CLIENT_IP_TRUSTED_PROXIES` | loopback و شبکه‌های خصوصی RFC1918 | شبکهٔ واقعی پروکسی | CIDRهای مجاز برای اعتماد به `X-Forwarded-For` |
| `AUTH_STEP_UP_TTL_MINUTES` | `10` | — | اعتبار تأیید دوباره (و انتخاب رمز بعد از کد پیامکی) |
| `AUTH_PASSWORD_MIN_LENGTH` | `6` | — | تنها قاعدهٔ رمز عبور |
| `AUTH_EMAIL_REGISTRATION_ENABLED` | `False` | — | ثبت‌نام قدیمی با ایمیل |
| `AUTH_EMAIL_OTP_ENABLED` | `True` | `True` همراه SMTP | ورود/ساخت حساب پس از اثبات مالکیت ایمیل؛ مستقل از ثبت‌نام قدیمی |
| `EMAIL_OTP_CODE_LENGTH` / `EMAIL_OTP_TTL_SECONDS` | `6` / `300` | — | حداقل شش رقم، پنج دقیقه اعتبار؛ محدودیت تلاش از `OTP_MAX_ATTEMPTS` |
| `PASSWORD_RESET_TIMEOUT` | `86400` | — | اعتبار لینک بازیابی ایمیلی (ثانیه) |
| `PASSWORD_RESET_FRONTEND_URL` | `http://localhost:8081` | `https://app.pharmenta.ir/reset-password` | لینک ایمیل بازیابی |
| `DJANGO_SUPERUSER_USERNAME` / `_EMAIL` / `_PASSWORD` | خالی | معمولاً خالی؛ رمز **راز** است | فقط `bootstrap_superuser` (در `release.sh`) می‌خواند. روی رانفلر مدیر با `createsuperuser` از کنسول ساخته می‌شود |

## پیامک و کد تأیید

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `SMSIR_API_KEY` | خالی | **راز** | کلید API پنل sms.ir |
| `SMSIR_OTP_TEMPLATE_ID` | `0` | شناسهٔ قالب تأییدشده | |
| `SMSIR_OTP_PARAMETER` | `CODE` | — | نام پارامتر کد در قالب |
| `SMSIR_VERIFY_URL` | `https://api.sms.ir/v1/send/verify` | — | |
| `SMSIR_TIMEOUT_SECONDS` | `10` | — | |
| `SMS_BACKEND` | `smsir` اگر کلید باشد، وگرنه `console` | — | `console` فقط در لاگ می‌نویسد |
| `OTP_CODE_LENGTH` | `5` | — | |
| `OTP_TTL_SECONDS` | `120` | — | |
| `OTP_MAX_ATTEMPTS` | `5` | — | |
| `OTP_RESEND_SECONDS` | `60` | — | |
| `OTP_MAX_PER_PHONE_PER_DAY` | `8` | — | |
| `OTP_WINDOW_SECONDS` | `600` | — | بازهٔ سقف‌های زیر |
| `OTP_MAX_PER_PHONE_PER_WINDOW` | `3` | — | کد برای هر شماره در هر بازه |
| `OTP_MAX_PER_IP_PER_WINDOW` | `100` | — | کد از هر IP در هر بازه؛ برای موج ثبت‌نام گروهی پشت CGNAT |
| `OTP_SEND_MAX_RETRIES` | `3` | — | retry ارسال صف‌شده (۲، ۴، ۸ ثانیه) داخل عمر ۱۲۰ ثانیه‌ای کد |
| `OTP_WORKER_CONCURRENCY` | `40` | — | threadهای worker صف `otp`؛ هم‌زمانی تماس با sms.ir/SMTP |

ارسال کد (SMS و ایمیل) از درخواست HTTP بیرون آمده و در صف `otp` انجام می‌شود؛ جزئیات و مراحل استقرار در [53-otp-queue.fa.md](53-otp-queue.fa.md).

`manage.py check --deploy` اگر پیامک تنظیم نباشد هشدار `accounts.W001` و اگر قالب نباشد `accounts.W002` می‌دهد. اگر کلید sms.ir در پنل به IP محدود شده باشد، IP خروجی سرور رانفلر باید در پنل sms.ir ثبت شود.

## ایمیل

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `EMAIL_BACKEND` | SMTP وقتی `EMAIL_HOST` تنظیم است، وگرنه کنسول | `django.core.mail.backends.smtp.EmailBackend` | کد ورود و بازیابی رمز. برای آزمون اتصال روی سرور، `python manage.py check_email_otp` را اجرا کنید |
| `EMAIL_CREDENTIALS_FILE` | خالی | مسیر فایل راز با مجوز `600` | JSON با کلیدهای مجاز SMTP؛ جایگزین اختیاری env و خارج از گیت/ایمیج؛ تنظیم محیطی اولویت دارد |
| `EMAIL_HOST` / `EMAIL_PORT` / `EMAIL_USE_TLS` | خالی / `587` / `True` | | |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | خالی | رمز **راز** است | |
| `EMAIL_USE_SSL` / `EMAIL_TIMEOUT` | `False` / `10` | بر اساس سرویس SMTP | SSL و STARTTLS هم‌زمان فعال نشوند؛ ارسال کد مستقیم و محدود به timeout است |
| `DEFAULT_FROM_EMAIL` | `no-reply@pharmexa.local` | | |

## محدودیت نرخ (throttling)

| متغیر | پیش‌فرض | کار |
|---|---|---|
| `DRF_ANON_THROTTLE_RATE` | `1000/hour` | درخواست بدون ورود، هر IP |
| `DRF_USER_THROTTLE_RATE` | خالی (بدون سقف) | همهٔ درخواست‌های هر کاربر واردشده |
| `DRF_BURST_THROTTLE_RATE` / `DRF_SUSTAINED_THROTTLE_RATE` | `120/min` / `5000/day` | |
| `DRF_AUTH_LOGIN_THROTTLE_RATE` | `5/min` | ورود |
| `DRF_AUTH_REGISTER_THROTTLE_RATE` | `5/hour` | ثبت‌نام ایمیلی |
| `DRF_AUTH_PASSWORD_RESET_REQUEST_THROTTLE_RATE` / `DRF_AUTH_PASSWORD_RESET_CONFIRM_THROTTLE_RATE` | `3/hour` / `5/hour` | بازیابی ایمیلی |
| `DRF_AUTH_OTP_REQUEST_THROTTLE_RATE` | `300/hour` | درخواست کد، هر IP (سقف هر شماره جداست) |
| `DRF_AUTH_OTP_VERIFY_THROTTLE_RATE` | `300/hour` | تأیید کد |
| `DRF_AUTH_PASSWORD_SET_THROTTLE_RATE` | `300/hour` | انتخاب رمز |
| `DRF_GUEST_SESSION_THROTTLE_RATE` | `20/hour` | ساخت حساب مهمان |
| `THROTTLE_FAIL_CLOSED_SCOPES` | ورود، ثبت‌نام، بازیابی، کد پیامکی، انتخاب رمز | این scopeها اگر کش در دسترس نباشد درخواست را رد می‌کنند |

این متغیرها و `OTP_*` بالا فقط **پیش‌فرض** هستند. در مدیریت (اپ ← محدودیت درخواست‌ها، [11-admin-consoles.md](11-admin-consoles.md#محدودیت-درخواستها)) می‌شود همه را خاموش کرد یا برای هر کدام عدد دیگری گذاشت. مقدار مدیریت بر env مقدم است.

## پرچم‌های قابلیت

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `QUIZ_API_ENABLED` | `False` | `True` | بدون آن، `/quiz/*` پاسخ 503 می‌دهد |
| `DATA_QUALITY_CENTER_ENABLED` | `True` | — | `/manage/data/` |
| `DATA_QUALITY_MIN_REASON_LENGTH` | `12` | — | حداقل طول دلیل هر درخواست ویرایش |
| `BILLING_CONSOLE_ENABLED` | `True` | — | `/manage/sales/` |

## صورتحساب و پرداخت

مقدارهایی که در کنسول فروش (`/manage/sales/gateway/`) تنظیم شوند بر این متغیرها مقدم‌اند.

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `BILLING_ENFORCEMENT_ENABLED` | base: `False`؛ production: `True` | — | اعمال پلن‌ها و سهمیه‌ها |
| `BILLING_GATEWAY` | base: `zarinpal`؛ local: `fake` | — | درگاه پیش‌فرض وقتی کنسول درگاهی ندارد. `fake` در production رد می‌شود |
| `BILLING_GATEWAY_TIMEOUT_SECONDS` | `15` | — | |
| `ZARINPAL_MERCHANT_ID` / `ZARINPAL_SANDBOX` | خالی / `False` | در کنسول یا اینجا؛ شناسه **راز** است | |
| `ZIBAL_MERCHANT` (یا `ZIBAL_MERCHANT_ID`) / `ZIBAL_SANDBOX` | خالی / `False` | در کنسول یا اینجا | |
| `BILLING_RETURN_URL` | `http://localhost:8081` | `https://app.pharmenta.ir` | دکمهٔ «برگشت به اپ» در صفحهٔ نتیجهٔ پرداخت |

درگاه سپ فقط از کنسول تنظیم می‌شود.

## دادهٔ مرجع (UpToDate و Lexicomp)

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `UPTODATE_MYSQL_URL` | خالی | **راز**؛ رشتهٔ اتصال MySQL نسخهٔ UpToDate | اگر باشد، UpToDate از MySQL خوانده می‌شود |
| `UPTODATE_MYSQL_TIMEOUT_SECONDS` | ۱۵ | — | مهلت خواندن/نوشتن سوکت؛ بدون آن یک کوئری معلق کل ورکر را دقیقه‌ها قفل می‌کرد |
| `UPTODATE_MYSQL_POOL_SIZE` | ۴ | — | تعداد اتصال هم‌زمان هر پروسهٔ وب؛ قبلاً یک اتصال با قفل سراسری بود |
| `UPTODATE_DB_DIR` | `/home/amir/Documents/UpToDate` | — (با MySQL استفاده نمی‌شود) | پوشهٔ SQLite؛ برای volume سرور در `/sd/uptodate`، متغیر سرویس را صریحاً روی همان مسیر تنظیم کنید؛ [راهنما](27-smart-search-preprocessing.fa.md#مسیر-منبع-روی-سرور-دارای-volume) |
| `LEXICOMP_DB_DIR` | `/home/amir/Documents/Lexicomp_Drug_Interactions` | مسیر پوشه روی دیسک سرویس بک‌اند | `interact.db` و `info.json` |

## بستهٔ آفلاین

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `OFFLINE_PACKAGE_SECRET` | خالی | **راز**؛ دقیقاً همان مقدار `.env` لپ‌تاپ | کلید اصلی همهٔ بسته‌ها. بعد از انتشار اولین بسته **هرگز** عوض نشود |
| `OFFLINE_S3_ENDPOINT_URL` | خالی | `https://s3-pish.runflare.cloud` | فقط نشانی سرور، بدون باکت و مسیر. دامنهٔ اختصاصی (`s3.pharmenta.ir`) را اینجا **نگذارید**: پراکسی آن هدر `Host` را عوض می‌کند و امضای همهٔ درخواست‌ها `SignatureDoesNotMatch` می‌شود |
| `OFFLINE_S3_DOWNLOAD_URL` | خالی | `https://s3.pharmenta.ir` | دامنه‌ای که لینک‌های دانلود اپ روی آن داده می‌شوند. لینک‌ها همچنان برای Endpoint امضا می‌شوند و فقط دامنه‌شان عوض می‌شود. خالی = خود Endpoint |
| `OFFLINE_S3_BUCKET` | خالی | `pharmenta-dl` | |
| `OFFLINE_S3_ACCESS_KEY_ID` / `OFFLINE_S3_SECRET_ACCESS_KEY` | خالی | **راز** | کلیدهای Object Storage |
| `OFFLINE_S3_REGION` | خالی | — | |
| `OFFLINE_S3_ADDRESSING_STYLE` | `path` | — | `path` یا `virtual` |
| `OFFLINE_S3_PREFIX` | خالی | — | پوشهٔ بسته‌ها داخل باکت |
| `OFFLINE_PACKAGES_DIR` | خالی | خالی | فقط توسعه: سرو بسته از پوشهٔ محلی |
| `OFFLINE_LICENSE_DAYS` | `30` | — | مدت استفادهٔ بدون اینترنت |
| `OFFLINE_URL_TTL_SECONDS` | `86400` | — | عمر لینک امضاشدهٔ دانلود |

## سایت

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `SITE_HOSTS` | `pharmenta.ir,site.localhost` | — | هاست‌هایی که سایت را می‌گیرند |
| `SITE_APP_URL` | `https://app.pharmenta.ir` | — | مقصد دکمه‌های «ورود به وب‌اپ» |
| `SITE_PUBLIC_URL` | `https://pharmenta.ir` | — | نشانی canonical، نقشهٔ سایت و فید؛ پیوندهای مدیریت به صفحه‌های سایت هم با آن ساخته می‌شوند |
| `MANAGE_PUBLIC_URL` | `http://127.0.0.1:8000/manage` در `local`، وگرنه `https://api.pharmenta.ir/manage` | — | نشانی مدیریت؛ `/panel/` و `/ops/` قدیمی روی دامنهٔ سایت به آن هدایت می‌شوند |
| `SITE_DRUG_ATC_PREFIXES` | `J01` | — | دسته‌هایی که صفحهٔ عمومی دارو روی سایت دارند (`/drugs/`)؛ پیشوند ATC با ویرگول، مثلاً `J01,C09`. خالی = دارونامه خاموش ([12-website.md](12-website.md)) |
| `SITE_EDITORIAL_NAME` | `تیم علمی فارمنتا` | — | نام نویسندهٔ صفحه‌های دارو و مقاله‌های بی‌نویسنده (روی صفحه و در دادهٔ ساختاریافته) |

## کانتینر و Gunicorn

| متغیر | پیش‌فرض | رانفلر | کار |
|---|---|---|---|
| `PORT` | `8000` | معمولاً رانفلر می‌گذارد | درگاه گوش دادن (`docker-start.sh`) |
| `APP_SERVER` | `asgi` | `asgi` | `asgi` = uvicorn با `WEB_CONCURRENCY` و `WEB_THREADS_PER_WORKER`؛ مقدار دیگر = Gunicorn با `GUNICORN_*` |
| `WEB_CONCURRENCY` | `max(2, 2×CPU+1)` | پیشنهاد: صریح، مثلاً `3` | تعداد worker. در کانتینر، تعداد CPU میزبان دیده می‌شود نه سهم کانتینر، پس بدون این متغیر ممکن است worker زیادی ساخته شود |
| `WEB_THREADS_PER_WORKER` | `8` | — | فقط ASGI: سقف هم‌زمانی هر worker (`WEB_CONCURRENCY × WEB_THREADS_PER_WORKER`) |
| `DB_CONN_MAX_AGE` | `0` | `0` | عمر اتصال پایدار؛ با pool باید `0` بماند |
| `DB_POOL_ENABLED` | `False` (وب ASGI خودش `1` می‌کند) | `True` | استخر اتصال مشترک فقط برای لایهٔ وب؛ `container_runtime.py` و `docker-start.sh` آن را برای همهٔ ورکرها و فرمان‌های غیروب روی `0` می‌گذارند |
| `DB_POOL_MIN_SIZE` / `DB_POOL_MAX_SIZE` / `DB_POOL_TIMEOUT` | `1` / `10` / `10` | — | حداقل/حداکثر اتصال هر pool و مهلت گرفتن اتصال (ثانیه) |
| `GUNICORN_THREADS` | `2` | — | فقط حالت Gunicorn؛ در `APP_SERVER=asgi` استفاده نمی‌شود |
| `GUNICORN_TIMEOUT` / `GUNICORN_GRACEFUL_TIMEOUT` | `60` / `30` | — | ثانیه؛ فقط حالت Gunicorn |
| `GUNICORN_KEEPALIVE` | `5` | — | |
| `GUNICORN_LOG_LEVEL` | `info` | — | |
| `GUNICORN_BIND` | `0.0.0.0:8000` | — | `docker-start.sh` با `--bind` بر آن مقدم است |

## اپ (فرانت‌اند)

متغیرهای اپ هنگام **ساخت** داخل بسته قرار می‌گیرند. تغییرشان یعنی بیلد دوباره، نه ری‌استارت.

| متغیر | کجا تنظیم می‌شود | مقدار production | کار |
|---|---|---|---|
| `EXPO_PUBLIC_API_BASE_URL` | محلی: `frontend/.env`؛ وب‌اپ: `ARG` در `Dockerfile.frontend`؛ موبایل: `env` در `eas.json` | `https://api.pharmenta.ir/api/v1` | نشانی API |
| `EXPO_BASE_URL` | `ARG` در `Dockerfile.frontend` | خالی | زیرمسیر سرو وب (مثلاً `/Learning_Platform` برای GitHub Pages) |
| `NGINX_ENTRYPOINT_WORKER_PROCESSES_AUTOTUNE` | `Dockerfile.frontend` | `1` | تعداد worker nginx بر اساس سهم CPU کانتینر |
| `ANDROID_ARCHS` | `env` در `eas.json` | `arm64-v8a,armeabi-v7a` (در `production-arm64` فقط `arm64-v8a`) | معماری‌هایی که بیلد اندروید برایشان ساخته می‌شود (`app.config.js`) |
| `ANDROID_COMPRESS_NATIVE_LIBS` | `env` در `eas.json` | `1` در پروفایل‌های APK | کتابخانه‌های بومی فشرده داخل APK؛ برای `play` خاموش است |

## متغیرهای منسوخ

این‌ها مال کد پیش از بازنویسی‌اند و نباید تنظیم شوند: `LEARNING_PRODUCT_ADAPTER`، `AI_DATA_PIPELINE_PROVIDER`.

## اعلان پشتیبانی

| متغیر | مقدار پیش‌فرض و کاربرد |
|---|---|
| `SUPPORT_PUSH_NOTIFICATIONS_ENABLED` | `False`؛ خاموش بودن گزینه‌ها، بنر پشتیبانی، ثبت و ارسال Push؛ چت و شمارنده فعال می‌مانند |
| `SUPPORT_WEB_PUSH_PUBLIC_KEY` | خالی؛ کلید عمومی VAPID |
| `SUPPORT_WEB_PUSH_PRIVATE_KEY` | خالی؛ مسیر فایل خصوصی PEM روی سرور |
| `SUPPORT_WEB_PUSH_SUBJECT` | `mailto:support@pharmenta.ir` |
| `SUPPORT_EXPO_ACCESS_TOKEN` | خالی؛ توکن سرور برای push security اختیاری Expo |
| `GOOGLE_SERVICES_JSON` | فقط هنگام بیلد فرانت؛ مسیر فایل تنظیمات Firebase اندروید، ترجیحاً متغیر فایل EAS |

[ساخت کلید وب و تنظیم FCM v1](17-sessions-activity-support.fa.md#اعلان-پاسخ-پشتیبانی) در سند ۱۷ شرح داده شده است. Firebase هنوز تنظیم نشده؛ افزودن متغیر بدون بارگذاری اعتبارنامهٔ FCM در EAS، ارسال اندروید را فعال نمی‌کند.

راهنمای کامل مراحل و کلید روشن/خاموش کردن در [سند ۱۸](18-notifications-setup.fa.md) است. برای تغییر پرچم، بک‌اند و worker باید با مقدار یکسان دوباره اجرا شوند؛ فرانت وضعیت را از `support/summary/` می‌خواند.

## اتصال سرچ هوشمند به ارائه‌دهندهٔ مدل

| متغیر | پیش‌فرض و کاربرد |
|---|---|
| `AI_LAB_ENABLED` | `False`؛ کلید اصلی سرچ هوشمند برای همهٔ روش‌های دسترسی |
| `AI_LAB_PUBLIC_ENABLED` | `False`؛ با `True` و روشن‌بودن کلید اصلی، همهٔ حساب‌های ثبت‌نام‌شدهٔ فعال قابلیت را می‌بینند؛ حساب موقت مهمان خودکار مجاز نمی‌شود. قابلیت `smart_search` در پلن، اعتبار، سهمیه و مجوز منابع مستقل بررسی می‌شوند؛ تغییر نقش کاربر لازم نیست |
| `AI_LAB_PREWARM_ENABLED` | `False`؛ آماده‌سازی جست‌وجوی UpToDate در هر worker پیش از پذیرش درخواست، بدون فراخوانی مدل |
| `AI_LAB_PREPROCESSED_MODE` | `prefer`؛ خواندن زیربخش و بند آماده از نسخهٔ کامل PostgreSQL؛ `off` برای مسیر قبلی، `require` برای الزام نسخهٔ آمادهٔ معتبر؛ نیازمند migration و ساخت روی محیط هدف؛ [سند ۲۷](27-smart-search-preprocessing.fa.md) |
| `AI_LAB_LEXICAL_ENABLED` | `True`؛ رتبه‌بندی هوشمند نامزدها و بندها بر اساس منظور سؤال، حداکثر ۱۶ بخش و ۱۸ بند/۲۴ هزار نویسه؛ `False` برای بودجه و خواندن قبلی؛ [سند ۲۸](28-smart-search-lexical.fa.md) |
| `AI_LAB_LOCAL_SELECTION_ENABLED` | `True`؛ انتخاب مستقیم شواهد بدون فراخوانی مدل برای بخش‌ها؛ همراه lexical فعال است؛ `False` برای مسیر فاز دو؛ [سند ۲۹](29-smart-search-local-selection.fa.md) |
| `AI_LAB_USER_IDS` | خالی؛ شناسه‌های کاربران آزمایشی با کاما، علاوه بر مدیر سامانه |
| `AI_LAB_MAX_CONCURRENT_JOBS` | `2`؛ ظرفیت مشترک job و executor، محدودهٔ عملیاتی ۱ تا ۱۶ |
| `AI_LAB_ROLLOUT_PERCENT` | `0`؛ مسیر انتشار درصدی با مجوز امضاشدهٔ معتبر؛ دسترسی مدیر، حساب‌های صریح آزمایشی و تنظیم مستقل `AI_LAB_PUBLIC_ENABLED` به این درصد وابسته نیست |
| `AI_LAB_RELEASE_APPROVAL_FILE` | خالی؛ فایل خصوصی `600` مجوز گیت کیفیت/زمان، وابسته به runtime و build، حداکثر ۷۲ ساعت |
| `AI_LAB_FRONTEND_BUNDLE_SHA256` | خالی؛ SHA-256 فایل اصلی JS اندازه‌گیری‌شده؛ برای تطبیق build در سرور فاقد export وب؛ [سند ۳۱](31-smart-search-release-evaluation.fa.md) |
| `AI_LAB_BASE_URL` | `https://api.gapgpt.app/v1`؛ آدرس پایهٔ قابل تغییر برای ارائه‌دهندهٔ سازگار با Chat Completions، شامل پیشوند مسیر/نسخه؛ فقط HTTPS؛ سرور `/chat/completions` را اضافه می‌کند |
| `AI_LAB_TIMEOUT_SECONDS` | `90`؛ سقف هر فراخوانی مدل |
| `AI_LAB_TOTAL_TIMEOUT_SECONDS` | `120`؛ بودجهٔ کل worker شامل انتظار صف؛ deadline تمام مراحل و retryها مشترک است |
| `AI_LAB_EXECUTOR_THREADS` | `0`؛ اندازهٔ thread pool در `AI_LAB_EXECUTOR=thread`؛ `0` یعنی از ظرفیت اسلات/job محاسبه شود |
| `AI_LAB_EMBEDDING_CACHE_TTL_SECONDS` | `3600`؛ مدت نگه‌داشتن نتیجهٔ embedding در کش مشترک (ثانیه) |
| `AI_LAB_MIN_CALL_BUDGET_SECONDS` | `1`؛ حداقل زمان باقی‌مانده برای آغاز درخواست مدل بعدی |
| `AI_LAB_MAX_PROVIDER_REQUESTS` | `12`؛ سقف درخواست واقعی provider در یک اجرای کامل، شامل سؤال‌های چندبخشی و retry |
| `AI_LAB_HTTP_POOL_ENABLED` | `True`؛ اتصال HTTPS پایدار در هر thread؛ با proxy صریح مسیر قدیمی حفظ می‌شود |
| `AI_LAB_HTTP_KEEPALIVE_SECONDS` | `30`؛ حداکثر بیکاری اتصال قابل استفادهٔ مجدد |
| `AI_LAB_RESPONSE_CACHE_ENABLED` | `True`؛ کش پاسخ کاملِ دارای تأیید ماشینی، خصوصی برای هر حساب و همراه کنترل مجدد منبع/مجوز |
| `AI_LAB_RESPONSE_CACHE_TTL_SECONDS` | `300`؛ TTL ورودی تازهٔ کش پاسخ؛ alias مستقل `ai_lab` از Redis موجود یا LocMem جدا استفاده می‌کند؛ [سند ۳۰](30-smart-search-cache-runtime.fa.md) |
| `AI_LAB_CREDENTIALS_FILE` | خالی؛ مسیر سروری فایل خصوصی با مجوز `600` |
| `AI_LAB_MODEL` | `gpt-6-luna`؛ شناسهٔ واقعی مدل برای تمام مراحل جست‌وجو؛ مستقل از اپ و قابل تغییر در سرور |
| `AI_LAB_API_KEY` | خالی؛ کلید سروری برای مدل انتخاب‌شده، مقدم بر کلید قدیمی و فایل خصوصی |
| `AI_LAB_REASONING_EFFORT` | اگر تعریف نشود، تنظیم قدیمی یا پیش‌فرض `low`؛ مقادیر `none`، `low`، `medium`، `high`، `xhigh` یا `max`؛ مقدار صریحاً خالی، پارامتر را ارسال نمی‌کند |
| `AI_LAB_LUNA_API_KEY` | نام قدیمی؛ فقط وقتی `AI_LAB_API_KEY` خالی است استفاده می‌شود |
| `AI_LAB_LUNA_REASONING_EFFORT` | نام قدیمی با پیش‌فرض `low`؛ فقط وقتی متغیر عمومی reasoning تعریف نشده استفاده می‌شود |

پس از تغییر متغیرها سرویس بک‌اند را restart کنید؛ تغییر مدل نیازی به ساخت دوبارهٔ اپ ندارد. مدل باید با endpoint چت، خروجی JSON و `max_completion_tokens` این اتصال سازگار باشد؛ سطح reasoning نیز باید توسط مدل پشتیبانی شود. در اجرای چندپردازه کش `throttle` باید مشترک باشد. هیچ متغیر فرانت‌اندی برای کلیدها تعریف نشده است. [تنظیم محلی و سرور](25-reference-chat-lab.fa.md).

برای عوض کردن ارائه‌دهنده، `AI_LAB_BASE_URL`، `AI_LAB_MODEL` و `AI_LAB_API_KEY` را مطابق همان سرویس تنظیم کنید؛ reasoning نیز متناسب با مدل باشد. آدرس پایه، خود endpoint کامل نیست: مثلاً `https://provider.example/custom/v1` به درخواست `https://provider.example/custom/v1/chat/completions` تبدیل می‌شود. نام میزبان بالا نمونه است. کلید فقط در `AI_LAB_API_KEY` قرار می‌گیرد و نباید در URL نوشته شود. APIهای دارای قرارداد متفاوت، علاوه بر تغییر آدرس به آداپتور جداگانه نیاز دارند.

### سرچ بر اساس عنوان و ذخیرهٔ بازخورد

مسیر جدید `outline-v1` سقف کل `AI_LAB_TOTAL_TIMEOUT_SECONDS` و انتخاب محلی lexical را اجرا نمی‌کند. `AI_LAB_TIMEOUT_SECONDS` مهلت هر اتصال مدل است. `AI_LAB_OUTLINE_MAX_PROVIDER_REQUESTS=0` سقف تعداد تلاش را غیرفعال می‌کند؛ مقدار مثبت سقف صریح هزینه است. `AI_LAB_FEEDBACK_DATABASE_URL` رازِ اتصال PostgreSQL مستقل و `AI_LAB_FEEDBACK_ENABLED` فعال‌سازی ثبت پاسخ/رأی است؛ URL باید به دیتابیس جدا اشاره کند. alias آن `ai_feedback` است و migration مستقل لازم دارد. [جزئیات](33-smart-search-outline-feedback.fa.md).

موتور جایگزین با `AI_LAB_SEARCH_ENGINE=hybrid` انتخاب می‌شود؛ پیش‌فرض لوکال تا تکمیل ارزیابی `outline` است. تنظیمات production فقط موتور hybrid با `AI_LAB_TAG_SCOPED_SEARCH=True` را می‌پذیرد؛ انتخاب `outline` یا حلقهٔ آزاد agent در production به `AI_LAB_ALLOW_LEGACY_PIPELINE=True` نیاز دارد (فقط برای بازگشت آگاهانه). `REFERENCE_SEARCH_DATABASE_URL` اتصال PostgreSQL مستقل بازیابی را تعریف می‌کند. embedding تنظیم‌های مستقل `AI_LAB_EMBEDDING_BASE_URL/MODEL/API_KEY/DIMENSIONS/REVISION` دارد؛ استفاده از کلید چت تنها با `AI_LAB_EMBEDDING_USE_CHAT_KEY=True` و base URL یکسان مجاز است. `AI_LAB_EXECUTOR=celery`، `AI_LAB_EVENT_REDIS_URL` و cache/lease مشترک برای production لازم‌اند. `AI_LAB_STREAM_ANSWER_DRAFTS=False` اسکلت پاسخ را تا جمع‌بندی نهایی حفظ می‌کند. بودجه‌های ساخت و راه‌اندازی در [سند ۳۶](36-smart-search-hybrid-implementation.fa.md) آمده‌اند؛ کلیدها فقط در محیط بک‌اند قرار می‌گیرند.

`AI_LAB_HYBRID_EVIDENCE_FOCUS=True` بندهای تکراری/کم‌ارتباط را پیش از ورودی مدل فیلتر می‌کند. `AI_LAB_HYBRID_EVIDENCE_MAX_PASSAGES=12` هدف نرم تعداد بند است؛ جزئیات ضروری رژیم و قیود منبع می‌توانند بیشتر از آن باشند. این تنظیم‌ها با محدودیت توکن زمینه یکسان نیستند و تغییرشان کش پاسخ و تأیید قبلی انتشار را معتبر نگه نمی‌دارد. خاموش‌کردن فیلتر فقط برای مقایسهٔ کنترل‌شده است. [رفتار و آزمون‌ها](40-smart-search-evidence-focus.fa.md).

مسیر embedding با `AI_LAB_EMBEDDING_BACKEND=openai|onnx` انتخاب می‌شود. درخواست خارجی به opt-in صریح `AI_LAB_EMBEDDING_REMOTE_ENABLED=True` نیاز دارد؛ پیش‌فرض False است و این گزینه ارتباطی با پاسخ‌گویی Luna ندارد. مسیر ONNX، فایل‌های `AI_LAB_LOCAL_EMBEDDING_DIR` و وابستگی‌های `backend/requirements-embedding-local.txt` را مصرف می‌کند و fallback خارجی ندارد. اجرای فعلی با کلید اختصاصی small، ابعاد ۱۵۳۶ و سقف مصرف در [سند ۳۸](38-purchased-small-embedding-build.fa.md) ثبت شده است.
