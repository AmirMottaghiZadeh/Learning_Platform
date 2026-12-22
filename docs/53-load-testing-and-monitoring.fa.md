# تست بار و پایش: Locust + Prometheus + Grafana در یک سرویس

تاریخ: ۲۰۲۶-۱۲-۱۳. هدف: ساخت بار واقعی کاربران روی سرور و دیدن هم‌زمان تأخیر، خطا، صف، مصرف حافظه/CPU، Postgres و Redis — بدون هزینهٔ provider و بدون ارسال پیامک واقعی.

## ۱. معماری

```
                 ┌──────────── سرویس deploy-loadtest (یک کانتینر) ────────────┐
اینترنت ── 8080 ─│ nginx (Basic Auth)                                          │
                 │   /            → Locust UI  :8089                           │
                 │   /grafana/    → Grafana    :3000  ← Prometheus :9090        │
                 │   /prometheus/ → Prometheus                                  │
                 │ Locust ── HTTP ──────────────► API / سایت (سرویس‌های موجود) │
                 │ Prometheus ── scrape ────────► GET /metrics (با Bearer)     │
                 └─────────────────────────────────────────────────────────────┘
```

- **Locust** کاربران را شبیه‌سازی می‌کند: ورود با رمز، جستجوی هوشمند (ثبت + polling نتیجه)، کیف پول، داشبورد پیشرفت، کوییز، مرور دارو، درس، ماشین‌حساب، مکمل، صفحات سایت و درخواست OTP.
- **Prometheus** هر ۱۵ ثانیه `/metrics` اپ و متریک‌های Locust را می‌خواند.
- **Grafana** داشبورد آمادهٔ «Pharmenta load test» را از فایل provisioning بالا می‌آورد.
- **nginx** همه را روی یک پورت با یک رمز عبور مشترک منتشر می‌کند؛ سرویس اضافه لازم نیست.

## ۲. مصرف منابع

| بخش | RAM معمول | توضیح |
|---|---:|---|
| Locust (master + کاربران) | ۱۵۰–۲۵۰ MB | با ۵۰–۲۰۰ کاربر |
| Prometheus (نگهداری ۶ ساعت) | ۱۵۰–۲۵۰ MB | سری‌های کم‌حجم |
| Grafana | ۲۰۰–۳۰۰ MB | یک داشبورد، SQLite |
| nginx + Python | ۳۰–۵۰ MB | |
| **جمع** | **~۶۰۰–۸۵۰ MB** | |

حداقل پیشنهادی **۱ GiB RAM و ۱ vCPU**؛ برای ۲۰۰ کاربر و نگهداری طولانی‌تر ۲ GiB. دیسک: حدود ۱٫۵–۲ GB برای ایمیج و ۱–۲ GB برای دادهٔ Prometheus/Grafana (بسته به مدت و تعداد سری). این سرویس **جدا از کانتینر اپ** است؛ گذاشتنش داخل کانتینر اپ هم ریسک OOM دارد و هم عددهای اندازه‌گیری را خراب می‌کند.

## ۳. تغییرات اپ (روی main)

- `GET /metrics` با فرمت Prometheus؛ فقط وقتی `METRICS_ENABLED=True` و `METRICS_TOKEN` تنظیم شده باشد پاسخ می‌دهد، وگرنه 404. توکن با هدر `Authorization: Bearer ...` بررسی می‌شود.
- متریک‌ها: درخواست و تأخیر هر route در پنجرهٔ ۵ دقیقه، حافظه/CPU/تسک کانتینر از cgroup، اتصال‌های Postgres، حافظه/کلید/کلاینت Redis، عمق صف‌های Celery، وضعیت `SearchRun`، اسلات فعال و عمر قدیمی‌ترین جستجوی در صف.
- **حالت تست**: با `LOADTEST_FAKE_PROVIDER=True` فقط برای حساب‌هایی که نام کاربری‌شان با `LOADTEST_USER_PREFIX` شروع می‌شود:
  - plan/writer/rerank/verify پاسخ جعلی معتبر می‌گیرند،
  - embedding بردار deterministic واحد می‌گیرد،
  - شماره‌های با `LOADTEST_PHONE_PREFIX` پیامک واقعی نمی‌گیرند،
  - کش پاسخ و rerank رد می‌شود تا دادهٔ جعلی به کاربر واقعی نرسد.
  بقیهٔ حساب‌ها کاملاً واقعی می‌مانند. یک prompt ناشناخته به‌جای حدس، خطای `LOADTEST_UNSUPPORTED_PROMPT` می‌دهد.
- `LOADTEST_SIMULATED_LATENCY_MS` (پیش‌فرض ۰): اگر می‌خواهید اشغال worker شبیه provider واقعی باشد، مثلاً ۱۵۰۰ بگذارید.

## ۴. آماده‌سازی سرور

### ۴.۱ اپ را از main منتشر کنید
متغیرهای زیر را در سرویس بک‌اند (و worker همان ایمیج) تنظیم و Redeploy کنید:

```dotenv
METRICS_ENABLED=True
METRICS_TOKEN=<یک توکن تصادفی حداقل ۳۲ کاراکتر>
LOADTEST_FAKE_PROVIDER=True
LOADTEST_USER_PREFIX=loadtest_
LOADTEST_PHONE_PREFIX=090000000
LOADTEST_SIMULATED_LATENCY_MS=0
```

برای این‌که بار از سقف‌های عادی رد نشود، موقتاً:
```dotenv
AI_LAB_HOURLY_LIMIT=1000
```
و اگر `AI_LAB_PUBLIC_ENABLED=False` است، شناسهٔ عددی حساب‌های تست را به `AI_LAB_USER_IDS` اضافه کنید (دستور پایین چاپش می‌کند). بعد از پایان تست، `LOADTEST_FAKE_PROVIDER=False` و سقف‌ها را برگردانید.

### ۴.۲ حساب‌های تست را بسازید
در ترمینال سرویس بک‌اند:

```bash
python manage.py create_loadtest_accounts --count 20
```

خروجی stdout لیست JSON برای `LOCUST_ACCOUNTS` است و stderr مقدار `AI_LAB_USER_IDS` را چاپ می‌کند. دستور بدون `LOADTEST_FAKE_PROVIDER=True` اجرا نمی‌شود تا اشتباهی حسابِ متصل به provider واقعی ساخته نشود.

بعد از پایان تست، حساب‌ها و کیف‌های اعتبارشان را با این دستور پاک کنید (پیش‌فرض `loadtest_1` تا `loadtest_100` است؛ `--dry-run` فقط فهرست می‌دهد):

```bash
python manage.py delete_loadtest_accounts --first 1 --last 100
```

حساب‌های `loadtest_` در فهرست کاربران پنل، خروجی CSV و گزارش اعتبار سرچ هوشمند نمایش داده نمی‌شوند و ثبت‌نام با این پیشوند رزرو شده است.

### ۴.۳ سرویس بار را بسازید
در پنل Runflare یک سرویس Docker جدید از همین مخزن با **شاخهٔ `deploy-loadtest`** بسازید. Dockerfile ریشهٔ این شاخه ایمیج سرویس بار است؛ این شاخه را با main merge نکنید (Dockerfile ریشه‌اش با اپ فرق دارد).

- پورت سرویس: `8080` (یا `PORT` که پنل می‌دهد).
- دیسک پایدار: یک مسیر به `/var/lib/prometheus` و یک مسیر به `/var/lib/grafana` (برای ماندن تاریخچه و تنظیمات).
- متغیرها:

```dotenv
APP_METRICS_URL=http://<آدرس-داخلی-بک‌اند>:8000/metrics
METRICS_TOKEN=<همان توکن بک‌اند>
LOCUST_HOST=https://api.pharmenta.ir
SITE_HOST=https://pharmenta.ir
LOCUST_USERS=20
LOCUST_SPAWN_RATE=2
LOCUST_RUN_TIME=10m          # خالی = تا وقتی خودتان Stop بزنید
LOCUST_ACCOUNTS=[{"username":"loadtest_1","password":"..."}]
BASIC_AUTH_USER=loadtest
BASIC_AUTH_PASSWORD=<رمز ورود به داشبورد و Locust>
GRAFANA_ADMIN_PASSWORD=<رمز ادمین Grafana؛ خالی = همان BASIC_AUTH_PASSWORD>
PROMETHEUS_RETENTION=6h
```

اگر `LOCUST_ACCOUNTS` طولانی شد، آن را در فایل بگذارید و `LOCUST_ACCOUNTS_FILE=/path/accounts.json` را تنظیم کنید.

## دستورهای آمادهٔ کاربران تست (اضافه و حذف)

این دو دستور همهٔ کارهای مربوط به حساب‌های `loadtest_` را از ترمینال انجام می‌دهند. اگر `--prefix` ندهید، از مقدار `LOADTEST_USER_PREFIX` در env (پیش‌فرض `loadtest_`) استفاده می‌شود. روی سرور در کنسول سرویس بک‌اند و روی لپ‌تاپ از پوشهٔ `backend` با `.venv/bin/python manage.py ...` اجرا کنید.

### اضافه‌کردن کاربر تست

```bash
# ۲۰ حساب: loadtest_1 تا loadtest_20
python manage.py create_loadtest_accounts --count 20

# ۱۰۰ حساب: loadtest_1 تا loadtest_100
python manage.py create_loadtest_accounts --count 100

# با پیشوند یا رمز دلخواه (رمز نمونه را با یک رمز موقت عوض کنید)
python manage.py create_loadtest_accounts --count 10 --prefix loadtest_ --password "<رمز-موقت>"
```

- بدون `LOADTEST_FAKE_PROVIDER=True` دستور خطا می‌دهد و حسابی نمی‌سازد؛ این حساب‌ها نباید به provider واقعی وصل شوند.
- خروجی `stdout` لیست JSON آمادهٔ `LOCUST_ACCOUNTS` است و `stderr` مقدار `AI_LAB_USER_IDS` را می‌دهد.
- تعداد مجاز `--count` بین ۱ تا ۵۰۰ است (پیش‌فرض ۲۰).
- اجرای دوباره روی نام‌های موجود، رمز همان حساب‌ها را با رمز تازه به‌روز می‌کند.

### حذف کاربر تست

```bash
# فقط دیدن فهرست، بدون حذف
python manage.py delete_loadtest_accounts --first 1 --last 100 --dry-run

# حذف loadtest_1 تا loadtest_100
python manage.py delete_loadtest_accounts --first 1 --last 100

# حذف ۲۰ حساب اول
python manage.py delete_loadtest_accounts --first 1 --last 20

# حذف محدودهٔ دلخواه با پیشوند مشخص
python manage.py delete_loadtest_accounts --first 1 --last 50 --prefix loadtest_
```

- پیش‌فرض `--first 1 --last 100` است؛ فقط نام‌های دقیقاً `loadtest_1` تا `loadtest_100` حذف می‌شوند و کاربران واقعی یا نام‌هایی مثل `loadtest_1_extra` دست نمی‌خورند.
- حساب‌های staff/superuser حذف نمی‌شوند و در خروجی گزارش می‌شوند.
- همراه هر حساب، کیف پول اعتبار سرچ هوشمند، رکوردهای مصرف و دفتر اعتبار، رویدادهای فعالیت، و سفارش‌های پرداخت‌نشده پاک می‌شوند؛ سفارش‌های پرداخت‌شده برای گزارش فروش به‌صورت جدا نگه داشته می‌شوند.
- این حساب‌ها در فهرست کاربران پنل، خروجی CSV و پنل اعتبار سرچ هوشمند دیده نمی‌شوند و نام کاربری با پیشوند `loadtest_` برای ثبت‌نام واقعی رزرو شده است.

خلاصهٔ گزینه‌ها:

| دستور | گزینه‌ها | پیش‌فرض |
|---|---|---|
| `create_loadtest_accounts` | `--count N`، `--prefix P`، `--password P` | `--count 20`، پیشوند از `LOADTEST_USER_PREFIX` |
| `delete_loadtest_accounts` | `--first N`، `--last N`، `--prefix P`، `--dry-run` | `--first 1 --last 100`، پیشوند از `LOADTEST_USER_PREFIX` |

## ۵. اجرا و مشاهده

- `https://<دامنه-سرویس>/` → رابط Locust (با Basic Auth). تعداد کاربر و نرخ افزایش را همان‌جا هم می‌توانید عوض کنید.
- `https://<دامنه-سرویس>/grafana/` → داشبورد «Pharmenta load test» با پنل‌های: کاربران و RPS و خطای Locust، درخواست/تأخیر/5xx هر route، حافظه و CPU کانتینر، اتصال‌های Postgres، Redis، صف‌های Celery، وضعیت جستجوها و اسلات‌ها.
- `https://<دامنه-سرویس>/prometheus/` → PromQL خام و وضعیت targetها (باید هر دو target `UP` باشند).

نکتهٔ اندازه‌گیری: متریک‌های `pharmenta_http_*` مقدار **پنجرهٔ ۵ دقیقه** هستند (gauge)، نه counter تجمعی؛ برای نرخ لحظه‌ای از `locust_*` استفاده کنید.

## ۶. چه چیزی واقعی است و چه چیزی جعلی

| بخش | حالت تست |
|---|---|
| HTTP، احراز هویت، throttle، DB، Redis، Celery، صف، اسلات، بازیابی، rerank، verify، نویسنده | واقعی |
| پاسخ مدل (plan/writer/rerank/verify) | جعلی معتبر و deterministic |
| embedding | بردار deterministic، بدون HTTP |
| پیامک | ارسال نمی‌شود؛ کد در outbox می‌ماند |
| کش پاسخ و rerank | رد می‌شود |
| هزینهٔ کیف پول | صفر (usage صفر گزارش می‌شود) |

## ۷. عیب‌یابی

- **همهٔ ۲۰۲ها 429 می‌شوند**: هر حساب فقط یک جستجوی فعال دارد و سقف ساعتی هم هست؛ تعداد حساب‌ها یا `AI_LAB_HOURLY_LIMIT` را بالا ببرید.
- **`/metrics` جواب 404 می‌دهد**: `METRICS_ENABLED` یا `METRICS_TOKEN` در سرویس اپ تنظیم نشده است.
- **Grafana صفحهٔ خالی نشان می‌دهد**: در `/prometheus/targets` وضعیت target اپ را ببینید؛ معمولاً آدرس داخلی یا توکن غلط است.
- **Locust صفحهٔ `locust_up 0`**: Locust هنوز بالا نیامده یا `--host` اشتباه است؛ لاگ کانتینر را ببینید.
- **بعد از تست، جواب‌های واقعی عوض شده‌اند**: `LOADTEST_FAKE_PROVIDER` را False کنید؛ فقط حساب‌های `loadtest_` جعلی بودند و بقیه تحت تأثیر نیستند.
