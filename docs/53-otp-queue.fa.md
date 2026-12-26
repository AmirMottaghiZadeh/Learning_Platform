# صف ارسال کد یک‌بارمصرف (SMS و ایمیل)

تاریخ: ۲۰۲۶-۱۲-۰۶

## چرا

ارسال کد پیامکی و ایمیل داخل همان درخواست HTTP انجام می‌شد. هر ارسال یک تماس همگام با sms.ir یا SMTP بود (با `SMSIR_TIMEOUT_SECONDS` پیش‌فرض ۱۰ ثانیه)، پس هر درخواست یک اسلات اجرا را تا پایان رفت‌وبرگشت با ارائه‌دهنده قفل می‌کرد. صد نفر که هم‌زمان ثبت‌نام می‌کردند، پشت هم صف می‌شدند نه پشت ارائه‌دهنده.

از این نسخه، درخواست فقط ردیف کد را می‌سازد و پیام را به صف Celery می‌سپارد؛ ارسال در worker اختصاصی صف `otp` انجام می‌شود.

## چه چیزی عوض شد

| فایل | تغییر |
|---|---|
| `backend/apps/accounts/otp.py` | `request_code` بعد از commit، تسک `accounts.send_otp_sms` را صف می‌کند؛ پیش از هر چیز پیکربندی SMS را بررسی می‌کند و اگر کلید/قالب نباشد ۵۰۳ می‌دهد |
| `backend/apps/accounts/email_otp.py` | همان الگو برای `accounts.send_otp_email` |
| `backend/apps/accounts/tasks.py` | دو تسک تازه با `OtpDeliveryTask`؛ retry کوتاه (۲، ۴، ۸ ثانیه) چون عمر کد ۱۲۰ ثانیه است |
| `backend/config/celery.py` | مسیر هر دو تسک به صف `otp` |
| `backend/config/settings/base.py` | صف `otp` در `PLATFORM_TASK_QUEUES`؛ `OTP_SEND_MAX_RETRIES`، `OTP_WORKER_CONCURRENCY`؛ سقف‌های تازه |
| `backend/docker-start.sh` | نقش `SERVICE_ROLE=otp-worker` با `--pool=threads` |
| `backend/container_runtime.py` | همان worker در نقش `web-with-ai-worker` هم بالا می‌آید |
| `backend/apps/core/migrations/0002_sync_otp_launch_limits.py` | ردیف `/manage/` را با سقف‌های تازه همگام می‌کند |

## رفتار

- درخواست کد **قبل از** پاسخ، ردیف را در دیتابیس commit می‌کند و بعد پیام را صف می‌کند؛ worker همیشه ردیف را می‌بیند.
- اگر broker پیام را نپذیرد، ارسال به همان درخواست برمی‌گردد (مثل ایمیل بازیابی رمز) تا کد گم نشود.
- با `CELERY_TASK_ALWAYS_EAGER` (پیش‌فرض محلی و تست) ارسال همگام می‌ماند؛ رفتار توسعه و تست عوض نشده است.
- کدی که کد تازه‌تری جایگزینش کرده (`consumed_at` پر شده) فرستاده نمی‌شود.
- اگر ارسال بعد از سه retry نهایی شکست بخورد، ردیف حذف می‌شود تا کاربر پشت فاصلهٔ ۶۰ ثانیه گیر نکند، و رویداد `otp_failed` با `reason=delivery_failed` ثبت می‌شود.

## سقف‌ها

| سقف | قبل | بعد |
|---|---|---|
| `OTP_MAX_PER_IP_PER_WINDOW` | ۱۰ در ۶۰۰ ثانیه | **۱۰۰ در ۶۰۰ ثانیه** |
| `auth_otp_request` (DRF، هر IP) | ۲۰ در ساعت | **۳۰۰ در ساعت** |
| `auth_otp_verify` (DRF، هر IP) | ۳۰ در ساعت | **۳۰۰ در ساعت** |
| `auth_password_set` (DRF، هر IP) | ۱۰ در ساعت | **۳۰۰ در ساعت** |
| سقف هر شماره | ۶۰ ثانیه فاصله، ۳ در ۱۰ دقیقه، ۸ در روز | بدون تغییر |

سقف هر شماره دست‌نخورده است؛ همان چیزی است که اعتبار پیامک را از سوءاستفاده حفظ می‌کند. مقادیر بالا هم در پیش‌فرض‌های env و هم در ردیف `RateLimitSettings` (بخش rate limit در `/manage/`) اعمال شده‌اند؛ اگر ردیف دستی عوض شود، همان اولویت دارد.

## کارهای استقرار روی رانفلر

۱. **سرویس Redis** (اگر هنوز ساخته نشده): `deploy/runflare/Dockerfile.redis` با `REDIS_PASSWORD` به‌عنوان secret، دیسک `/data`، پورت خصوصی ۶۳۷۹. جزئیات در [۴۶](46-smart-search-runflare-deployment.fa.md).

۲. **متغیرهای سرویس وب** (از secrets پنل؛ مقدارها را در گیت نگذارید):

```text
REDIS_URL              = redis://:REDIS_PASSWORD@INTERNAL_HOST:6379/0
CACHE_URL              = redis://:REDIS_PASSWORD@INTERNAL_HOST:6379/1
THROTTLE_CACHE_URL     = redis://:REDIS_PASSWORD@INTERNAL_HOST:6379/2
CELERY_BROKER_URL      = redis://:REDIS_PASSWORD@INTERNAL_HOST:6379/3
CACHE_BACKEND          = django.core.cache.backends.redis.RedisCache
CELERY_RUN_TASKS_IN_REQUEST = False
CACHE_LOCATION         = (حذف شود تا از CACHE_URL استفاده شود)
```

۳. **سرویس تازهٔ فرستنده**، از همان image و همان شاخه، با همهٔ متغیرهای بالا و فقط این تفاوت‌ها:

```text
SERVICE_ROLE        = otp-worker
OTP_WORKER_CONCURRENCY = 40
```

اگر ترجیح می‌دهید سرویس جدا نسازید، نقش `web-with-ai-worker` هم worker صف `otp` را بالا می‌آورد؛ اما در موج ثبت‌نام، CPU را با وب و سرچ شریک می‌شود.

۴. **بررسی سلامت** پس از دیپلوی:

```bash
REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli -h INTERNAL_HOST -p 6379 ping
celery -A config inspect active_queues     # باید otp در فهرست باشد
python manage.py shell -c "from apps.core import ratelimit; print(ratelimit.current().otp)"
```

۵. **سقف نرخ sms.ir** و **سقف اتصال هم‌زمان SMTP** را در پنل خود ارائه‌دهنده چک کنید. کد فقط می‌تواند صف و retry را درست انجام دهد؛ اگر حساب sms.ir مثلاً ۱۰ پیام در ثانیه اجازه بدهد، صد پیام حداقل ۱۰ ثانیه می‌شود.

## اندازه‌گیری

```bash
cd backend
.venv/bin/python manage.py otp_load_test --count 100 --concurrency 20 --latency-ms 300
```

دستور فقط با `SMS_BACKEND=console` اجرا می‌شود، شماره‌های ساختگی می‌سازد، در پایان پاک می‌کند، و زمان کل و p50/p95 هر درخواست را چاپ می‌کند. اندازه‌گیری ۲۰۲۶-۱۲-۰۶ روی لپ‌تاپ توسعه با تأخیر شبیه‌سازی‌شده:

| هم‌زمانی | تأخیر ارائه‌دهنده | زمان کل ۱۰۰ درخواست |
|---|---|---|
| ۲۰ | ۳۰۰ms | ۲٫۵۴ ثانیه |
| ۴۰ | ۳۰۰ms | ۱٫۶۹ ثانیه |
| ۱۰ | ۱۰۰۰ms | ۱۱٫۲۵ ثانیه |

این عددها مسیر «درخواست + ارسال» را می‌سنجند، نه صف واقعی Redis و نه تأخیر واقعی sms.ir. برای عدد تولید باید همین آزمون روی سرور با worker واقعی اجرا شود.

## نکتهٔ امنیتی

کد خام فقط به‌صورت HMAC در دیتابیس ذخیره می‌شود، اما برای ارسال باید به تسک برسد؛ پس کد به‌عنوان آرگومان پیام Celery در Redis می‌نشیند. Redis پورت خصوصی با رمز دارد و پیام پس از مصرف ack و حذف می‌شود. عمر کد ۱۲۰ ثانیه است. اگر این سطح از قرار گرفتن کد در صف پذیرفتنی نیست، جایگزین این است که کد رمزنگاری‌شده در ردیف ذخیره شود و تسک آن را باز کند — تغییر جداگانه‌ای است.
