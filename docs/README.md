# مستندات فارمنتا

فارمنتا (Pharmenta) اپ آموزشی داروسازی است: دارونامهٔ دوزبانه، آزمون، برنامهٔ مطالعه، مرجع‌های بالینی (UpToDate، Lexicomp، Medscape)، ماشین‌حساب‌های بالینی و فروش اشتراک. این پوشه مرجع واحد همهٔ اطلاعات فنی پروژه است، از نوشتن کد تا دیپلوی و نگهداری.

نقشهٔ ساختار و جریان فایل‌ها در ۲۰۲۶-۱۱-۰۷ با کد محلی تطبیق داده شد. برای دنبال کردن شروع اپ، درخواست API، جست‌وجو، بستهٔ آفلاین و انتشار، از [16-code-flows.md](16-code-flows.md) شروع کنید. سندهای ۱۴ و برنامهٔ جست‌وجو معماری هدف و کارهای باقی‌مانده را هم دارند؛ وضعیت پیاده‌سازی فعلی در نقشه و سندهای ۳ تا ۵ مشخص شده است.

> نام قدیمی پروژه «Pharmexa» بود. این نام هنوز در شناسه‌های فنی دیده می‌شود (مثلاً `slug` پروژهٔ EAS، دیتابیس `pharmexa_dev`، کلیدهای ذخیره‌سازی `pharmexa.*`). این شناسه‌ها عمداً عوض نشده‌اند، چون تغییرشان داده‌ها و نصب‌های موجود را می‌شکند. شناسهٔ بستهٔ اپ پیش از اولین انتشار به `com.pharmenta.learning` عوض شد.

## فهرست

| # | فایل | محتوا | مخاطب اصلی |
|---|---|---|---|
| ۱ | [01-overview.md](01-overview.md) | معرفی محصول، قابلیت‌ها، معماری، دامنه‌ها و سرویس‌ها، ساختار مخزن | همه |
| ۲ | [02-local-setup.md](02-local-setup.md) | راه‌اندازی محیط توسعه روی لپ‌تاپ، اجرا و تست | توسعه‌دهنده |
| ۳ | [03-backend.md](03-backend.md) | بک‌اند Django: ساختار، اپ‌ها، احراز هویت، صورتحساب، قواعد کدنویسی | توسعه‌دهنده |
| ۴ | [04-frontend.md](04-frontend.md) | اپ Expo (اندروید، iOS، وب): ساختار، ناوبری، کش، آفلاین، PWA | توسعه‌دهنده |
| ۵ | [05-api.md](05-api.md) | قرارداد API نسخهٔ ۱: قواعد، خطاها و فهرست کامل مسیرها | توسعه‌دهنده |
| ۶ | [06-configuration.md](06-configuration.md) | همهٔ متغیرهای محیطی بک‌اند و فرانت‌اند و مقدار درست هر محیط | توسعه‌دهنده، مسئول دیپلوی |
| ۷ | [07-data.md](07-data.md) | منبع‌های داده و همهٔ دستورهای ایمپورت، اکسپورت و بستهٔ آفلاین | مسئول داده |
| ۸ | [08-deployment.md](08-deployment.md) | دیپلوی روی رانفلر، شاخهٔ `deploy-web`، Object Storage، بیلد اپ موبایل، CI | مسئول دیپلوی |
| ۹ | [09-operations.md](09-operations.md) | مانیتورینگ، لاگ، بکاپ، رازها و چیزهایی که باید امن نگه داشته شوند، عیب‌یابی | مسئول نگهداری |
| ۱۰ | [10-commands.md](10-commands.md) | مرجع سریع همهٔ دستورها | همه |
| ۱۱ | [11-admin-consoles.md](11-admin-consoles.md) | مدیریت یکپارچه (`/manage/`): ورود، دسترسی‌ها، خانه، فروش، کیفیت داده، ادمین Django | مدیر |
| ۱۲ | [12-website.md](12-website.md) | سایت و بلاگ `pharmenta.ir`، پنل محتوا، نقش‌ها، خرید از سایت | مدیر، توسعه‌دهنده |
| ۱۳ | [13-offline-storage.md](13-offline-storage.md) | مسیر دانلودهای UpToDate و Lexicomp، حفظ داده پس از آپدیت، مجوز و جایگزینی بسته‌ها | توسعه‌دهنده، مسئول دیپلوی |
| ۱۴ | [14-search-architecture-proposal.fa.md](14-search-architecture-proposal.fa.md) | وضعیت لغو طرح پیشین جست‌وجوی هوشمند آفلاین و مرز آن با جست‌وجوی فعال اپ | مالک محصول، توسعه‌دهنده |
| ۱۵ | [15-android-signing.fa.md](15-android-signing.fa.md) | ساخت keystore با EAS، دانلود کلید و رمزها داخل پروژه، قواعد ignore و بیلدهای بعدی | توسعه‌دهنده، مسئول انتشار |
| ۱۶ | [16-code-flows.md](16-code-flows.md) | نقشهٔ فایل‌های فعلی و جریان شروع اپ، API، جست‌وجو، آفلاین، انتقال داده و انتشار | توسعه‌دهنده |
| ۱۷ | [17-sessions-activity-support.fa.md](17-sessions-activity-support.fa.md) | سقف دو دستگاه، IP و سیستم‌عامل، heatmap، چت و راه‌اندازی اعلان وب و اندروید | توسعه‌دهنده، مدیر، مسئول انتشار |
| ۱۸ | [18-notifications-setup.fa.md](18-notifications-setup.fa.md) | راهنمای کامل Firebase، FCM، EAS، APK، VAPID، آزمون نهایی و کلید خاموش/روشن کردن اعلان | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۱۹ | [19-quiz-navigation-and-flashcard-removal.fa.md](19-quiz-navigation-and-flashcard-removal.fa.md) | آزمون با دسته و زیردسته، ناوبری سه‌گزینه‌ای و حذف سوابق فلش‌کارت | توسعه‌دهنده، مسئول انتشار |
| ۲۰ | [20-pediatric-dose.fa.md](20-pediatric-dose.fa.md) | تنظیم دوز اطفال، طرح مرحله‌ای منتخب، API، موتور و همگام‌سازی منبع | توسعه‌دهنده، مسئول داده و انتشار |
| ۲۱ | [21-drug-chemistry.fa.md](21-drug-chemistry.fa.md) | دریافت PubChem، نمایش پیش‌فرض فرمول و ساختار، بازبینی تطبیق، فایل‌ها و آزمون‌های نهایی | توسعه‌دهنده، بازبین، مسئول انتشار |
| ۲۲ | [22-pubchem-sar-research.fa.md](22-pubchem-sar-research.fa.md) | نتیجهٔ بررسی SAR، دادهٔ قابل دریافت و مرز امکانات هنوز پیاده‌سازی‌نشده | مالک پروژه، مسئول داده، توسعه‌دهنده |
| ۲۳ | [23-lexicomp-translation-cost.fa.md](23-lexicomp-translation-cost.fa.md) | منبع خواندن Lexicomp، حجم دو ستون و برآورد توکن و هزینهٔ ترجمه | مالک پروژه، مسئول داده |
| ۲۴ | [24-offline-smart-search-removal.fa.md](24-offline-smart-search-removal.fa.md) | حذف پایلوت هوشمند آفلاین با حفظ کامل جست‌وجوی فعال و tagging | توسعه‌دهنده، مسئول انتشار |
| ۲۵ | [25-reference-chat-lab.fa.md](25-reference-chat-lab.fa.md) | سرچ هوشمند UpToDate با مدل و ارائه‌دهندهٔ قابل تنظیم، روند جست‌وجو و ارجاع مستقیم به بند منبع | مالک پروژه، توسعه‌دهنده |
| ۲۶ | [26-smart-search-phase0.fa.md](26-smart-search-phase0.fa.md) | فاز صفر بدون بردارسازی: مجموعهٔ ۱۰۰ سؤال، زمان‌سنجی، اجرای محدود، تطبیق ارجاع و بازبینی پاسخ | مالک پروژه، توسعه‌دهنده |
| ۲۷ | [27-smart-search-preprocessing.fa.md](27-smart-search-preprocessing.fa.md) | فاز یک: ذخیرهٔ نسخه‌دار مقاله، سلسله‌مراتب بخش و بندها؛ ساخت، ادامه، بررسی و راه‌اندازی روی سرور | مالک پروژه، توسعه‌دهنده |
| ۲۸ | [28-smart-search-lexical.fa.md](28-smart-search-lexical.fa.md) | فاز دو: رتبه‌بندی منظور سؤال، ایندکس واژگانی بندها و محدودسازی متن ورودی مدل؛ استقرار و ارزیابی | مالک پروژه، توسعه‌دهنده |
| ۲۹ | [29-smart-search-local-selection.fa.md](29-smart-search-local-selection.fa.md) | فاز سه: انتخاب مستقیم بندها روی سرور، مسیر معمول سه فراخوانی، نمایش بخش‌ها و تنظیم برگشت | مالک پروژه، توسعه‌دهنده |
| ۳۰ | [30-smart-search-cache-runtime.fa.md](30-smart-search-cache-runtime.fa.md) | فاز چهار: کش خصوصی پاسخ معتبر، اتصال پایدار HTTPS، بودجهٔ اجرا و بررسی cold/hit | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۳۱ | [31-smart-search-release-evaluation.fa.md](31-smart-search-release-evaluation.fa.md) | فاز پنج: آزمون کامل، بار واقعی، زمان نمایش، بازبینی خصوصی و شرط انتشار | مالک پروژه، بازبین، مسئول انتشار |
| ۳۲ | [32-smart-search-first-line-regimens.fa.md](32-smart-search-first-line-regimens.fa.md) | اطلاعات مصرف دارو در پاسخ خط اول، شواهد مکمل و کنترل کفایت | مالک پروژه، بازبین، توسعه‌دهنده |
| ۳۳ | [33-smart-search-outline-feedback.fa.md](33-smart-search-outline-feedback.fa.md) | انتخاب عنوان‌ها پیش از متن، تکمیل خواسته‌ها و بازخورد در PostgreSQL مستقل | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۳۴ | [34-smart-search-observed-uptogpt.fa.md](34-smart-search-observed-uptogpt.fa.md) | تحلیل trace و آزمایش زندهٔ UpToGPT، بازیابی ترکیبی، استریم متن و مقایسهٔ زمان‌ها | مالک پروژه، توسعه‌دهنده |
| ۳۵ | [35-smart-search-hybrid-redesign-plan.fa.md](35-smart-search-hybrid-redesign-plan.fa.md) | برنامهٔ تأییدشدهٔ بازطراحی و معیار عبور: قطعات متن، embedding، بازیابی ترکیبی، حلقهٔ مدل و زیرساخت استریم | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۳۶ | [36-smart-search-hybrid-implementation.fa.md](36-smart-search-hybrid-implementation.fa.md) | اجرای موتور ترکیبی، تنظیم PostgreSQL/Redis/worker، ساخت بودجه‌دار و نتایج آزمون | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۳۷ | [37-embedding-model-review.fa.md](37-embedding-model-review.fa.md) | بررسی small، هزینهٔ رسمی، بازیابی مدل و کش قدیمی EmbeddingGemma و محدودیت بازاستفاده | مالک پروژه، توسعه‌دهنده |
| ۳۸ | [38-purchased-small-embedding-build.fa.md](38-purchased-small-embedding-build.fa.md) | اجرای API خریداری‌شدهٔ small، سقف مصرف، تخمین زمان، نظارت و ادامهٔ امن | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۳۹ | [39-smart-search-status-deployment.fa.md](39-smart-search-status-deployment.fa.md) | وضعیت تأییدشدهٔ نسل کامل، فاصله تا پاسخ زیر ۲۰ ثانیه، کارهای باقی‌مانده و انتقال امن به سرور | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۴۰ | [40-smart-search-evidence-focus.fa.md](40-smart-search-evidence-focus.fa.md) | حذف شواهد کم‌ارتباط پیش از مدل، فشرده‌سازی تاریخچه و حفظ رژیم/قیود درمان | مالک پروژه، توسعه‌دهنده |
| ۴۱ | [41-smart-search-credits.fa.md](41-smart-search-credits.fa.md) | هدیهٔ ۱۰۰ اعتباری، بسته‌های شارژ، نرخ دلاری/تومانی، تعرفه و مدیریت یکپارچه؛ ظرفیت هم‌زمان | مالک پروژه، مدیر فروش، توسعه‌دهنده |
| ۴۲ | [42-search-media-pdf-email-clinical.fa.md](42-search-media-pdf-email-clinical.fa.md) | طرح ۲ سرچ، رسانه‌های اصلی آپتودیت، خروجی PDF، ورود ایمیلی، TGJU و مسیر بالینی | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۴۳ | [43-smart-search-postpay-quality-ai.fa.md](43-smart-search-postpay-quality-ai.fa.md) | ترتیب رسانه/پاسخ/منابع، حذف رزرو و اعتبار پس از سرچ، طرح‌های منتخب ورود و ابزار AI کیفیت داده | مالک پروژه، مدیر داده، توسعه‌دهنده |
| ۴۴ | [44-smart-search-connected-evidence.fa.md](44-smart-search-connected-evidence.fa.md) | تکمیل همان زیربخش، پیوند مستقیم دارونامه/جدول، حفظ زمینه و آزمون منابع | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۴۵ | [45-smart-search-question-understanding.fa.md](45-smart-search-question-understanding.fa.md) | فهم یکپارچهٔ سناریوی بالینی، اهداف دارویی/بیماری/تداخل، تگ چند موجودیت و بررسی هدف پاسخ | مالک پروژه، توسعه‌دهنده، بازبین |
| ۴۶ | [46-smart-search-runflare-deployment.fa.md](46-smart-search-runflare-deployment.fa.md) | استقرار Docker در رانفلر، PostgreSQL/Redis/worker، snapshot مشترک و انتقال بدون API بردارها | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| ۴۷ | [47-smart-search-server-step-by-step.fa.md](47-smart-search-server-step-by-step.fa.md) | راهنمای واحد اجرای سرور با وضعیت فعلی، رفع کرش رمز، محل هر دستور و ادامه تا انتقال/آزمون | مالک پروژه، مسئول استقرار |
| ۴۸ | [48-smart-search-runflare-incidents.fa.md](48-smart-search-runflare-incidents.fa.md) | گزارش رخدادهای رانفلر: رمز و Redis/worker، import کامل، شکست‌های HNSW، سهمیهٔ دیسک، ری‌استارت و ناهماهنگی کاتالوگ PostgreSQL | مالک پروژه، مسئول استقرار و نگهداری |
| ۴۹ | [49-design-prototype-decisions.fa.md](49-design-prototype-decisions.fa.md) | سند ادغام‌شدهٔ آرشیو طراحی: طرح انتخاب‌شده و کد نهایی برای دوز اطفال، سرچ هوشمند، جدول و پیشنهاد UpToDate، پشتیبانی و مفاهیم سایت | مالک محصول، توسعه‌دهنده |
| ۵۰ | [50-smart-search-capacity-queue.fa.md](50-smart-search-capacity-queue.fa.md) | ظرفیت هم‌زمان، صف انتظار، اندازهٔ زیرساخت و تست بار سرچ هوشمند |
| ۵۱ | [51-smart-search-capacity-runbook.fa.md](51-smart-search-capacity-runbook.fa.md) | چک‌لیست گام‌به‌گام اجرای ظرفیت و صف روی سرور |
| ۵۲ | [52-smart-search-latency-and-evidence.fa.md](52-smart-search-latency-and-evidence.fa.md) | نقشهٔ کال‌های مدل، زمان‌گیری دیتابیس و بردارسازی، و اصلاح کامل‌بودن شواهد (دوز زیر برچسب) |
| ۵۳ | [53-otp-queue.fa.md](53-otp-queue.fa.md) | صف ارسال SMS/ایمیل، سقف‌های ثبت‌نام گروهی، نقش `otp-worker`، متغیرهای Redis و اندازه‌گیری صد ثبت‌نام هم‌زمان | مسئول استقرار، توسعه‌دهنده |
| ۵۳ (بار) | [53-load-testing-and-monitoring.fa.md](53-load-testing-and-monitoring.fa.md) | تست بار Locust، پایش Prometheus/Grafana و دستورهای آمادهٔ ساخت و حذف حساب‌های تست | مسئول استقرار، توسعه‌دهنده |
| ۵۴ | [54-mcqa-pharmacology-exam.fa.md](54-mcqa-pharmacology-exam.fa.md) | آزمون فارماکولوژی از بانک MedMCQA، تطبیق خودکار دارو/ATC، پنهان‌کردن بانک AI از مسیر آزمون و اطلاع‌رسانی خودارزیابی مونوگراف | توسعه‌دهنده، مالک پروژه |
| ۵۶ | [56-smart-search-single-path-structured-streaming.fa.md](56-smart-search-single-path-structured-streaming.fa.md) | حذف کامل مسیر fast، قطعی‌سازی planner/rerank/writer، نگاشت برند ایرانی به ژنریک، تکمیل و audit دوز داروهای توصیه‌شده و استریم بلوک‌محور با سایتیشن | توسعه‌دهنده، مالک پروژه |
| — | [search/README.md](search/README.md) | مسیر جست‌وجوی عادی و هوشمند، گزارش‌های زمان‌گیری و سابقهٔ طرح حذف‌شده | مالک محصول، توسعه‌دهنده |
| — | [اجرای معماری tagging و پیوندها](search/smart-search-tag-scoped-implementation-2026-11-18.fa.md) | اصلاح مسیر بحرانی، دامنهٔ محدود منابع، نقشهٔ پیوند آماده، استریم و فرمان‌های استقرار | مالک پروژه، توسعه‌دهنده، مسئول انتشار |
| — | [گلوگاه‌های پیاده‌سازی سرچ هوشمند](search/smart-search-implementation-latency-issues-2026-11-18.fa.md) | فراخوانی‌های سریالی، FTS کند، نگهداشت اتصال، هزینهٔ انتشار استریم و ترتیب اصلاح با شواهد ۱۸ نوامبر | مالک پروژه، توسعه‌دهنده، مسئول نگهداری |

## آرشیو طراحی رابط

[تصمیم‌های طراحی رابط](49-design-prototype-decisions.fa.md): سند ادغام‌شدهٔ آرشیو نمونه‌ها؛ طرح انتخاب‌شده و کد نهایی برای دوز اطفال (طرح ۲)، جست‌وجوی هوشمند (خانهٔ ۱، سرچ ۱، برگهٔ پایین ۲)، جدول‌های UpToDate (مرجع دقیق + تمام‌صفحه)، پیشنهاد عبارت UpToDate (کشوی راهنما)، پشتیبانی (مدیریت ۲، چت ۱) و انتخاب‌های سند ۴۳. خود HTMLهای نمونه و اسکرین‌شات‌ها در ۲۰۲۶-۱۱-۲۵ حذف شدند و از تاریخچهٔ گیت قابل بازیابی‌اند.

[پنج مدل صفحهٔ بیماری‌ها و گایدلاین‌ها](designs/browse-2026-11/README.fa.md) (۲۰۲۶-۱۱-۲۶): گالری زندهٔ پنج چیدمان برای بازطراحی فهرست مقاله‌ها؛ بعد از انتخاب مالک، مدل منتخب در اپ پیاده می‌شود.

## سندهای دیگر مخزن

این‌ها مستند فنی نیستند و جداگانه نگهداری می‌شوند:

| فایل | محتوا |
|---|---|
| [`../PHASES.md`](../PHASES.md) | نقشه و تاریخچهٔ فازهای بازنویسی |
| [`seo-plan.fa.md`](seo-plan.fa.md) | برنامهٔ سئو، تنظیمات گوگل و robots.txt (همراه `seo-keywords.fa.csv` و `seo-ga4-head.html`) |
| [`icon-prompts.md`](icon-prompts.md) | پرامپت‌های ساخت آیکون‌های اپ |
| `atc-codes-removed.csv` | فهرست کدهای ATC حذف‌شده از دادهٔ درس‌نامه |
| [`../AGENTS.md`](../AGENTS.md)، [`../CLAUDE.md`](../CLAUDE.md) | دستورالعمل دستیارهای هوش مصنوعی که روی مخزن کار می‌کنند |

## قرارداد نگهداری این مستندات

- هر تغییری که رفتار، دستور، متغیر محیطی یا مسیر API را عوض می‌کند، در همان کامیت در فایل مربوط ثبت شود.
- تغییر زنجیرهٔ فایل‌ها و منبع داده در [نقشهٔ جریان](16-code-flows.md) هم ثبت شود. طرح‌های آینده را با مسیر عملیاتی فعلی مشخصاً جدا کنید؛ ساخت زیرساخت یا نمونهٔ آزمایشی را به معنی انتشار قابلیت ننویسید.
- گزارش‌های [search/history/](search/history/README.md) سابقه‌اند. ارجاع به فایل حذف‌شده به شکل مسیر آرشیوی نوشته می‌شود؛ پیوند به فایل موجود باید از محل فعلی سند قابل باز شدن باشد.
- مقدار هیچ رازی (کلید، رمز، توکن) در این مستندات نوشته نمی‌شود؛ فقط نام متغیر و جای نگهداری‌اش. فهرست رازها در [09-operations.md](09-operations.md#رازها-و-چیزهایی-که-باید-امن-نگه-داشته-شوند) است.
- مسیرهای لپ‌تاپ توسعه (مثل `/home/amir/Documents/...`) همان پیش‌فرض‌هایی هستند که در کد آمده‌اند. روی سیستم دیگر با گزینهٔ `--source` یا متغیر محیطی عوض می‌شوند.
- شکل دقیق هر پاسخ API در Swagger زنده هم هست: `https://api.pharmenta.ir/api/v1/docs/`.
