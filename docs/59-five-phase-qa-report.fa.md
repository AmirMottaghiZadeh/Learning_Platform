# گزارش خروجی واقعی ۵ فاز — پنج سؤال گزارش‌شده

- تاریخ: 2026-12-27
- منبع: ترِیس‌های واقعی لوکال در `.private/qa-traces/` (قبل/بعد از اصلاحات) که از طریق `/tmp/qa_inspect/trace_stage3.py` و مدل/provider واقعی گرفته شده‌اند.
- هر فاز دقیقاً همان چیزی است که خواسته شد: (۱) پاک‌سازی تگ/اسکوپ/ریشه، (۲) قفل کانال‌ها و انتخاب روی اسکوپ، (۳) دوز/اولویت مونوگراف و جدول، (۴) سلسله‌مراتب/فوکوس/پاسخ، (۵) تست/بازترِیس/مستند/کامیت.

## سؤال: عفونت ادراری بدون عارضه — انتخاب آنتی‌بیوتیک

### تحلیل ریشه‌ای
در گیت scope، `condition_catalog` برای search اسکوپ‌شده خالی بود و تگ‌های عمومی (`uncomplicated`, `antibiotics`) و intent اشتباه `adverse` برای «بدون عارضه» وارد scope می‌شدند؛ در نتیجه hierarchy مقالهٔ `Treatment of uncomplicated gonorrhea` را انتخاب می‌کرد و جدول `Oral antimicrobial options for acute simple cystitis in nonpregnant adults` (دارای دوز هر دارو) وارد شواهد نمی‌شد و پاسخ به «500 mg twice daily» بدون نام دارو تکیه می‌کرد.

### اصلاحات سیستمی
- گسترش `_GENERIC_TAG_ALIASES` و حذف تگ‌های عمومی از `tag_topic_ids` (نسخهٔ کش v2)
- حذف intent اشتباه `adverse` برای «بدون عارضه/بی‌عارضه/فاقد عارضه» در persian.py
- استفاده از `scope.roots` به‌عنوان condition catalog در search اسکوپ‌شده و سخت‌تر کردن گیت hierarchy
- افزودن جدول‌های دوز/رژیم به `ordered_evidence` و محافظت از media passages در `_admit_evidence`
- قانون ترجمه: دوز فقط همراه نام دارو نقل شود؛ `_mentions_alias_fa` برای نام‌های فارسی

### فاز ۱ — تگ/اسکوپ/ریشه (قبل) — `r58_uti.json` | status=ok elapsed_ms=19622.3
- conditions: `[{"name": "uncomplicated urinary tract infection", "status": "reported"}]`
- objectives: `["drug_therapy", "treatment"]` | intent: `drug_therapy`
- tag_queries: `["uncomplicated urinary tract infection", "uncomplicated cystitis treatment", "simple cystitis antibiotic treatment", "simple uti treatment", "simple uti", "uncomplicated", "antibiotics"]`
- roots (9):
  - 8063 — Acute simple cystitis in female adults
  - 16109 — Acute complicated urinary tract infection (including pyelonephritis) in adults
  - 8059 — Acute simple cystitis in male adults
  - 3908 — Approach to the adult with recurrent infections
  - 8054 — Catheter-associated urinary tract infection in adults
  - 8066 — Emphysematous urinary tract infections
  - 15892 — Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents
  - 3148 — Pseudomonas aeruginosa infections of the eye, ear, urinary tract, gastrointestinal tract, and central nervous system
  - 14606 — Approach to infection in the older adult
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (قبل)
- search query: `Antibiotic selection for acute uncomplicated urinary tract infection` | passages: 61 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["8063", "16109", "8059", "3908", "8054", "8066", "15892", "3148", "14606"]`
- hierarchy: articles=1 subtrees=3 subtree_sections=19 paragraphs=69
- evidence_focus: mode=vector input=190 selected=18 tokens=20832→4659 off_scope=0
- selected_media: `8`
- admit: input=61 admitted=21 budget=4291 used=4286
- admitted passages (article | section | media | dose | chars):
  - 8063 | Acute simple cystitis in female adults | Empiric antimicrobial selection | media=False | dose=False | 215
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 370
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 793
  - 8059 | Acute simple cystitis in male adults | Antimicrobial selection | media=False | dose=False | 504
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 137
  - 9229 | Ceftriaxone: Drug information | Dosing: Adult | media=False | dose=True | 252
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | SUMMARY AND RECOMMENDATIONS | media=False | dose=True | 454
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | Azithromycin plus gentamicin | media=False | dose=True | 756
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | Other cephalosporins | media=False | dose=True | 989
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | Gepotidacin | media=False | dose=False | 896
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 372
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | Zoliflodacin | media=False | dose=False | 391
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | Gepotidacin | media=False | dose=True | 279
  - 9229 | Ceftriaxone: Drug information | Dosing: Adult | media=False | dose=False | 149
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 589
  - 9229 | Ceftriaxone: Drug information | Dosing: Adult | media=False | dose=True | 308
  - 8675 | Ertapenem: Drug information | Dosing: Adult | media=False | dose=True | 248
  - 8675 | Ertapenem: Drug information | Dosing: Adult | media=False | dose=False | 79
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | High risk of MDR infection | media=False | dose=True | 883
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | High risk of MDR infection | media=False | dose=True | 441
  - 15892 | Treatment of uncomplicated gonorrhea (Neisseria gonorrhoeae infection) in adults and adolescents | SUMMARY AND RECOMMENDATIONS | media=False | dose=True | 347

### فاز ۳ — دوز/مونوگراف/جدول (قبل)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 10
  - 9229 | Dosing: Adult | 252 chars
  - 15892 | SUMMARY AND RECOMMENDATIONS | 454 chars
  - 15892 | Azithromycin plus gentamicin | 756 chars
  - 15892 | Other cephalosporins | 989 chars
  - 15892 | Gepotidacin | 279 chars
  - 9229 | Dosing: Adult | 308 chars
  - 8675 | Dosing: Adult | 248 chars
  - 16109 | High risk of MDR infection | 883 chars
  - 16109 | High risk of MDR infection | 441 chars
  - 15892 | SUMMARY AND RECOMMENDATIONS | 347 chars
- dose_validation: `{"expected": true, "covered": false, "missing": ["ceftriaxone", "ertapenem"], "drugs": ["ceftriaxone", "ertapenem"], "repair": {"attempted": false, "succeeded": null, "missing": ["ceftriaxone", "ertapenem"]}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (قبل)
- status: partial | lookup_kind: topic | coverage: ['dose'] | elapsed_ms: 19622.3
- output items: 2
  - article=None | Acute simple cystitis in female adults | Empiric antimicrobial selection
  - article=None | Acute simple cystitis in male adults | Antimicrobial selection
- answer chars: 961

### فاز ۱ — تگ/اسکوپ/ریشه (بعد) — `r58_final_uti.json` | status=ok elapsed_ms=27626.2
- conditions: `[{"name": "uncomplicated urinary tract infection", "status": "reported"}]`
- objectives: `["drug_therapy", "treatment"]` | intent: `drug_therapy`
- tag_queries: `["uncomplicated urinary tract infection", "uncomplicated cystitis treatment", "uncomplicated cystitis antibiotic selection", "simple uti treatment", "simple uti", "uncomplicated", "antibiotics"]`
- roots (9):
  - 8063 — Acute simple cystitis in female adults
  - 16109 — Acute complicated urinary tract infection (including pyelonephritis) in adults
  - 8059 — Acute simple cystitis in male adults
  - 3908 — Approach to the adult with recurrent infections
  - 8054 — Catheter-associated urinary tract infection in adults
  - 8066 — Emphysematous urinary tract infections
  - 3148 — Pseudomonas aeruginosa infections of the eye, ear, urinary tract, gastrointestinal tract, and central nervous system
  - 14606 — Approach to infection in the older adult
  - 1093 — Complications of stroke: An overview
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (بعد)
- search query: `Antibiotic selection uncomplicated urinary tract infection` | passages: 59 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["8063", "16109", "8059", "3908", "8054", "8066", "3148", "14606", "1093"]`
- hierarchy: articles=5 subtrees=15 subtree_sections=15 paragraphs=120
- evidence_focus: mode=vector input=180 selected=18 tokens=22111→6229 off_scope=0
- selected_media: `7`
- admit: input=59 admitted=13 budget=4153 used=4090
- admitted passages (article | section | media | dose | chars):
  - 8063 | Acute simple cystitis in female adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 338
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 589
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 793
  - 8059 | Acute simple cystitis in male adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 574
  - 8054 | Catheter-associated urinary tract infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 556
  - 8066 | Emphysematous urinary tract infections | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 685
  - 8059 | Acute simple cystitis in male adults | Oral antimicrobial options for acute simple cystitis in nonpregnant adults | media=True | dose=True | 5540
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | Other hospitalized patients | media=False | dose=True | 594
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | Other hospitalized patients | media=False | dose=False | 376
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | Low risk of MDR infection | media=False | dose=True | 646
  - 16109 | Acute complicated urinary tract infection (including pyelonephritis) in adults | Regimen selection | media=False | dose=True | 918
  - 8059 | Acute simple cystitis in male adults | Antimicrobial selection | media=False | dose=True | 1338
  - 8063 | Acute simple cystitis in female adults | First-line antimicrobial options | media=False | dose=False | 567

### فاز ۳ — دوز/مونوگراف/جدول (بعد)
- admitted media/table passages: 1
  - 8059 | Acute simple cystitis in male adults | Oral antimicrobial options for acute simple cystitis in nonpregnant adults | 5540 chars
- admitted passages containing dose numbers: 5
  - 8059 | Oral antimicrobial options for acute simple cystitis in nonpregnant adults | 5540 chars
  - 16109 | Other hospitalized patients | 594 chars
  - 16109 | Low risk of MDR infection | 646 chars
  - 16109 | Regimen selection | 918 chars
  - 8059 | Antimicrobial selection | 1338 chars
- dose_validation: `{"expected": true, "covered": true, "missing": [], "drugs": ["levofloxacin", "ciprofloxacin"], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (بعد)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 27626.2
- output items: 2
  - article=None | Acute simple cystitis in male adults | Oral antimicrobial options for acute simple cystitis in nonpregnant adults
  - article=None | Acute simple cystitis in female adults | First-line antimicrobial options
- answer chars: 3714
- excerpt matching «Nitrofurantoin»:
    > **نتیجهٔ کلی:** در بزرگسالان غیرباردار مبتلا به سیستیت ساده، انتخاب آنتی‌بیوتیک باید با توجه به حساسیت‌های قبلی ادرار، مقاومت میکروبی منطقه، سابقهٔ مصرف آنتی‌بیوتیک در سه ماه اخیر، حساسیت دارویی، تحمل و امکان پایبندی به درمان، دسترسی و هزینه انجام شود. اگر چند گزینه مناسب باشند، معمولاً **nitrofurantoin** یا **trimethoprim-sulfamethoxazole** بر **fosfomycin** یا **pivmecillinam** ترجیح دارند؛ اگر بیمار در سه ماه گذشته یکی از این داروها را مصرف کرده، داروی دیگری انتخاب می‌شود.
- excerpt matching «Cefpodoxime»:
    > - بتالاکتام‌ها گزینهٔ جایگزین‌اند، اما به‌دلیل اثربخشی کمتر و احتمال بیشتر عوارض، انتخاب خط دوم محسوب می‌شوند: **amoxicillin-clavulanate**، 500 mg خوراکی دو بار در روز؛ **cefadroxil**، 500 mg خوراکی دو بار در روز؛ **cefpodoxime**، 100 mg خوراکی دو بار در روز؛ یا **cephalexin**، 500 mg خوراکی دو بار در روز یا 250 mg هر ۶ ساعت. مدت هرکدام ۵ تا ۷ روز برای زنان و ۷ روز برای مردان است؛ دوز **amoxicillin-clavulanate** بر اساس جزء آموکسی‌سیلین است.
- excerpt matching «گزینه‌های خط اول و دوز»:
    > **گزینه‌های خط اول و دوز:**

### فاز ۵ — بازترِیس نهایی و جمع‌بندی
- بازترِیس با کد نهایی: status=ok elapsed_ms=27626.2 | status نهایی: `answered`
- تست‌های مرتبط: تغییرات این مورد در تست‌های `apps.ai_retrieval.test_retrieval`, `apps.ai_retrieval.test_media`, `apps.ai_lab.test_hybrid_agent` پوشش داده شده‌اند.

### پاسخ نهایی کامل (بعد) — گزیدهٔ ابتدایی
```text
**نتیجهٔ کلی:** در بزرگسالان غیرباردار مبتلا به سیستیت ساده، انتخاب آنتی‌بیوتیک باید با توجه به حساسیت‌های قبلی ادرار، مقاومت میکروبی منطقه، سابقهٔ مصرف آنتی‌بیوتیک در سه ماه اخیر، حساسیت دارویی، تحمل و امکان پایبندی به درمان، دسترسی و هزینه انجام شود. اگر چند گزینه مناسب باشند، معمولاً **nitrofurantoin** یا **trimethoprim-sulfamethoxazole** بر **fosfomycin** یا **pivmecillinam** ترجیح دارند؛ اگر بیمار در سه ماه گذشته یکی از این داروها را مصرف کرده، داروی دیگری انتخاب می‌شود.

**گزینه‌های خط اول و دوز:**

- **Nitrofurantoin monohydrate/macrocrystals:** 100 mg خوراکی، روزی دو بار؛ ۵ روز برای زنان و ۷ روز برای مردان. در صورت نگرانی از پیلونفریت زودرس یا کلیرانس کراتینین کمتر از 30 mL/min از آن اجتناب می‌شود.

- **Trimethoprim-sulfamethoxazole (TMP-SMX):** یک قرص دابل‌استرِنگث (160/800 mg) خوراکی، روزی دو بار؛ ۳ روز برای زنان و ۷ روز برای مردان. اگر مقاومت منطقه‌ای شناخته‌شده بیش از ۲۰٪ باشد، از آن اجتناب می‌شود. برای افراد دارای حساسیت به سولفونامید ولی نه به تری‌متوپریم، **trimethoprim** به‌تنهایی 100 mg خوراکی، روزی دو بار به مدت ۳ روز، در صورتی قابل‌طرح است که مقاومت منطقه‌ای کمتر از ۲۰٪ باشد.

- **Fosfomycin:** پودر 3 g حل‌شده در آب، خوراکی و تک‌دوز؛ در نگرانی از پیلونفریت زودرس استفاده نشود. به‌دلیل حفظ فعالیت علیه برخی ارگانیسم‌های چنددارومقاوم و نگرانی از افزایش مقاومت با مصرف بیش‌ازحد، معمولاً برای احتمال عفونت مقاوم یا زمانی که سایر گزینه‌های خط اول قابل‌استفاده نیستند نگه داشته می‌شود.

- **Pivmecillinam:** دوز مورد تأیید FDA برابر 185 mg پایهٔ دارو، خوراکی، سه بار در روز است؛ مدت درمان ۳ تا ۷ روز برای زنان و ۷ روز برای مردان است. در برخی کشورهای اروپایی دوز 400 mg نمک HCl، خوراکی، سه بار در روز استفاده می‌شود؛ مدت درمان با این دوز ۳ تا ۵ روز برای زنان و ۷ روز برای مردان است. در مردان به‌خوبی بررسی نشده و خط اول محسوب نمی‌شود؛ در نگرانی از پیلونفریت زودرس از آن اجتناب می‌شود.

**جایگاه جایگزین‌ها:**

- بتالاکتام‌ها گزینهٔ جایگزین‌اند، اما به‌دلیل اثربخشی کمتر و احتمال بیشتر عوارض، انتخاب خط دوم محسوب می‌شوند: **amoxicillin-clavulanate**، 500 mg خوراکی دو بار در روز؛ **cefadroxil**، 500 mg خوراکی دو بار در روز؛ **cefpodoxime**، 100 mg خوراکی دو بار در روز؛ یا **cephalexin**، 500 mg خوراکی دو بار در روز یا 250 mg هر ۶ ساعت. مدت هرکدام ۵ تا ۷ روز برای زنان و ۷ روز برای مردان است؛ دوز **amoxicillin-clavulanate** بر اساس جزء آموکسی‌سیلین است.

- فلوروکینولون‌ها با وجود اثربخشی بالا، به‌دلیل عوارض و افزایش مقاومت، فقط وقتی گزینه‌های دیگر قابل‌استفاده نیستند یا در مردانی که احتمال درگیری پروستات مطرح است به‌کار می‌روند: **ciprofloxacin**، 250 mg خوراکی دو
```

## سؤال: هلیکوباکتر پیلوری با توجه به مقاومت دارویی

### تحلیل ریشه‌ای
مقالهٔ درست در scope بود ولی جدول‌های media (First-line treatment regimens… / Salvage regimens…) در admission به‌دلیل روابط orphan و سقف بودجه حذف می‌شدند و writer هم به نام رژیم‌ها بسنده می‌کرد بدون دوز اجزای BQT و رژیم‌های نجات.

### اصلاحات سیستمی
- افزودن `_regimen_table` و اولویت `regimen_tables` (حداکثر ۲ جدول با بیشترین هم‌پوشانی با پرس‌وجو و اولویت ریشه)
- محافظت از تمام passages دارای media در `_admit_evidence` تا با drop رابطه حذف نشوند
- قانون ترجمه: شمارش کامل دوز داروها/فرکانس/مدت هر رژیم مستند و منع گفتن «دوز در دسترس نیست» وقتی جدول هست

### فاز ۱ — تگ/اسکوپ/ریشه (قبل) — `r58_hpylori.json` | status=ok elapsed_ms=22657.5
- conditions: `[{"name": "Helicobacter pylori infection", "status": "reported"}]`
- objectives: `["treatment", "drug_therapy"]` | intent: `treatment`
- tag_queries: `["helicobacter pylori infection", "helicobacter pylori treatment", "helicobacter pylori", "attention", "treatment of helicobacter pylori"]`
- roots (9):
  - 140619 — Treatment of Helicobacter pylori infection in adults
  - 11 — Helicobacter pylori and gastroesophageal reflux disease
  - 31 — Acute and chronic gastritis due to Helicobacter pylori
  - 14409 — Helicobacter pylori: Diagnosis and management in the pediatric patient
  - 20 — Approach to the adult with dyspepsia
  - 24 — Overview of complications of peptic ulcer disease
  - 34 — Approach to the patient with large gastric folds
  - 2617 — Risk factors for gastric cancer
  - 4710 — Treatment of extranodal marginal zone lymphoma of mucosa-associated lymphoid tissue (MALT lymphoma)
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (قبل)
- search query: `Helicobacter pylori treatment resistance adult` | passages: 58 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["140619", "11", "31", "14409", "20", "24", "34", "2617", "4710"]`
- hierarchy: articles=1 subtrees=3 subtree_sections=9 paragraphs=22
- evidence_focus: mode=vector input=114 selected=20 tokens=13354→4755 off_scope=0
- selected_media: `3`
- admit: input=58 admitted=27 budget=4332 used=4327
- admitted passages (article | section | media | dose | chars):
  - 140619 | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 368
  - 140619 | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 186
  - 140619 | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 410
  - 140619 | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=True | 390
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=True | 792
  - 140619 | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns | media=False | dose=True | 283
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=True | 474
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=True | 488
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=False | 694
  - 148132 | Bismuth subcitrate: International drug information (concise) | Dosage Range | media=False | dose=True | 81
  - 148132 | Bismuth subcitrate: International drug information (concise) | Dosage Range | media=False | dose=True | 209
  - 140619 | Treatment of Helicobacter pylori infection in adults | Rifabutin triple therapy | media=False | dose=True | 687
  - 140619 | Treatment of Helicobacter pylori infection in adults | Gastric acid suppression | media=False | dose=True | 801
  - 9863 | Rifabutin: Drug information | Dosing: Adult | media=False | dose=True | 356
  - 140619 | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns | media=False | dose=False | 625
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=False | 589
  - 9273 | Clarithromycin: Drug information | Dosing: Adult | media=False | dose=True | 479
  - 140619 | Treatment of Helicobacter pylori infection in adults | Key considerations | media=False | dose=False | 691
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior treatment with more than one regimen | media=False | dose=False | 463
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior treatment with more than one regimen | media=False | dose=False | 507
  - 9273 | Clarithromycin: Drug information | Dosing: Adult | media=False | dose=False | 105
  - 9393 | Doxycycline: Drug information | Dosing: Adult | media=False | dose=True | 200
  - 9393 | Doxycycline: Drug information | Dosing: Adult | media=False | dose=False | 206
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior treatment with more than one regimen | media=False | dose=False | 971
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior treatment with more than one regimen | media=False | dose=False | 227
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy | media=False | dose=False | 207
  - 140619 | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 207

### فاز ۳ — دوز/مونوگراف/جدول (قبل)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 12
  - 140619 | SUMMARY AND RECOMMENDATIONS | 390 chars
  - 140619 | Bismuth quadruple therapy preferred | 792 chars
  - 140619 | Attention to resistance patterns | 283 chars
  - 140619 | Bismuth quadruple therapy preferred | 474 chars
  - 140619 | Bismuth quadruple therapy preferred | 488 chars
  - 148132 | Dosage Range | 81 chars
  - 148132 | Dosage Range | 209 chars
  - 140619 | Rifabutin triple therapy | 687 chars
  - 140619 | Gastric acid suppression | 801 chars
  - 9863 | Dosing: Adult | 356 chars
  - 9273 | Dosing: Adult | 479 chars
  - 9393 | Dosing: Adult | 200 chars
- dose_validation: `{"expected": true, "covered": true, "missing": [], "drugs": ["metronidazole"], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (قبل)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 22657.5
- output items: 17
  - article=None | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS
  - article=None | Treatment of Helicobacter pylori infection in adults | Gastric acid suppression
  - article=None | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Bismuth subcitrate: International drug information (concise) | Dosage Range
  - article=None | Treatment of Helicobacter pylori infection in adults | SUMMARY AND RECOMMENDATIONS
  - article=None | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns
- answer chars: 3310

### فاز ۱ — تگ/اسکوپ/ریشه (بعد) — `r58_final_hpylori.json` | status=ok elapsed_ms=28171.0
- conditions: `[{"name": "Helicobacter pylori infection", "status": "reported"}]`
- objectives: `["treatment", "drug_therapy"]` | intent: `treatment`
- tag_queries: `["helicobacter pylori treatment", "helicobacter pylori eradication regimen", "helicobacter pylori infection", "helicobacter pylori", "attention", "treatment of helicobacter pylori"]`
- roots (9):
  - 140619 — Treatment of Helicobacter pylori infection in adults
  - 11 — Helicobacter pylori and gastroesophageal reflux disease
  - 31 — Acute and chronic gastritis due to Helicobacter pylori
  - 14409 — Helicobacter pylori: Diagnosis and management in the pediatric patient
  - 20 — Approach to the adult with dyspepsia
  - 24 — Overview of complications of peptic ulcer disease
  - 34 — Approach to the patient with large gastric folds
  - 2617 — Risk factors for gastric cancer
  - 4710 — Treatment of extranodal marginal zone lymphoma of mucosa-associated lymphoid tissue (MALT lymphoma)
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (بعد)
- search query: `Adult Helicobacter pylori treatment selection based on antibiotic resistance` | passages: 60 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["140619", "11", "31", "14409", "20", "24", "34", "2617", "4710"]`
- hierarchy: articles=2 subtrees=6 subtree_sections=15 paragraphs=79
- evidence_focus: mode=vector input=141 selected=19 tokens=15394→4888 off_scope=0
- selected_media: `3`
- admit: input=60 admitted=10 budget=4174 used=4162
- admitted passages (article | section | media | dose | chars):
  - 140619 | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns | media=False | dose=False | 625
  - 140619 | Treatment of Helicobacter pylori infection in adults | First-line treatment regimens for H. pylori infection in treatment-naïve adults | media=True | dose=True | 3126
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=False | 589
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=False | 759
  - 140619 | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred | media=False | dose=True | 488
  - 140619 | Treatment of Helicobacter pylori infection in adults | Salvage regimens for persistent H. pylori infection | media=True | dose=True | 6740
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy | media=False | dose=True | 585
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy | media=False | dose=False | 330
  - 140619 | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy | media=False | dose=True | 366
  - 140619 | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns | media=False | dose=True | 283

### فاز ۳ — دوز/مونوگراف/جدول (بعد)
- admitted media/table passages: 2
  - 140619 | Treatment of Helicobacter pylori infection in adults | First-line treatment regimens for H. pylori infection in treatment-naïve adults | 3126 chars
  - 140619 | Treatment of Helicobacter pylori infection in adults | Salvage regimens for persistent H. pylori infection | 6740 chars
- admitted passages containing dose numbers: 6
  - 140619 | First-line treatment regimens for H. pylori infection in treatment-naïve adults | 3126 chars
  - 140619 | Bismuth quadruple therapy preferred | 488 chars
  - 140619 | Salvage regimens for persistent H. pylori infection | 6740 chars
  - 140619 | Prior bismuth quadruple therapy | 585 chars
  - 140619 | Prior bismuth quadruple therapy | 366 chars
  - 140619 | Attention to resistance patterns | 283 chars
- dose_validation: `{"expected": true, "covered": true, "missing": [], "drugs": ["metronidazole", "rifabutin"], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (بعد)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 28171.0
- output items: 10
  - article=None | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns
  - article=None | Treatment of Helicobacter pylori infection in adults | Attention to resistance patterns
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Treatment of Helicobacter pylori infection in adults | First-line treatment regimens for H. pylori infection in treatment-naïve adults
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Treatment of Helicobacter pylori infection in adults | Bismuth quadruple therapy preferred
  - article=None | Treatment of Helicobacter pylori infection in adults | Salvage regimens for persistent H. pylori infection
  - article=None | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy
  - article=None | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy
  - article=None | Treatment of Helicobacter pylori infection in adults | Prior bismuth quadruple therapy
- answer chars: 6650
- excerpt matching «درمان نجات»:
    > **عفونت پایدار پس از درمان و انتخاب بر اساس حساسیت:** در درمان نجات، رژیم باید آنتی‌بیوتیک‌هایی متفاوت از دوره‌های قبلی داشته باشد. اگر آزمون حساسیت در دسترس نیست، انتخاب را بر اساس رژیم‌های قبلی انجام می‌دهند و نباید رژیم‌های حاوی clarithromycin یا levofloxacin را بدون اثبات حساسیت سویه به همان داروها به‌کار برد.
- excerpt matching «rifabutin»:
    > در بیمار بدون آلرژی واقعی به پنی‌سیلین که قبلاً رژیم چهارتایی بیسموتِ بهینه‌شده گرفته است، گزینه‌های معمول شامل درمان سه‌دارویی rifabutin، درمان دوتایی vonoprazan-amoxicillin یا درمان دوتایی PPI با دوز بالا و amoxicillin است؛ مقاومت به rifabutin و amoxicillin در ایالات متحده نادر گزارش شده است.
- excerpt matching «metronidazole»:
    > **نتیجهٔ کلی:** انتخاب درمان هلیکوباکتر پیلوری به سابقهٔ درمان، حساسیت داروییِ سویه و احتمال مقاومت منطقه‌ای بستگی دارد. مقاومت به clarithromycin و levofloxacin با شکست درمان ارتباط قوی دارد؛ در مقابل، مقاومت به metronidazole به‌تنهایی معمولاً مانع موفقیت درمان چهارتایی بیسموتِ بهینه‌شده نیست، اگر metronidazole با بیسموت و با دوز کافی مصرف شود.
- excerpt matching «بیسموت»:
    > **نتیجهٔ کلی:** انتخاب درمان هلیکوباکتر پیلوری به سابقهٔ درمان، حساسیت داروییِ سویه و احتمال مقاومت منطقه‌ای بستگی دارد. مقاومت به clarithromycin و levofloxacin با شکست درمان ارتباط قوی دارد؛ در مقابل، مقاومت به metronidazole به‌تنهایی معمولاً مانع موفقیت درمان چهارتایی بیسموتِ بهینه‌شده نیست، اگر metronidazole با بیسموت و با دوز کافی مصرف شود.

### فاز ۵ — بازترِیس نهایی و جمع‌بندی
- بازترِیس با کد نهایی: status=ok elapsed_ms=28171.0 | status نهایی: `answered`
- تست‌های مرتبط: تغییرات این مورد در تست‌های `apps.ai_retrieval.test_retrieval`, `apps.ai_retrieval.test_media`, `apps.ai_lab.test_hybrid_agent` پوشش داده شده‌اند.

### پاسخ نهایی کامل (بعد) — گزیدهٔ ابتدایی
```text
**نتیجهٔ کلی:** انتخاب درمان هلیکوباکتر پیلوری به سابقهٔ درمان، حساسیت داروییِ سویه و احتمال مقاومت منطقه‌ای بستگی دارد. مقاومت به clarithromycin و levofloxacin با شکست درمان ارتباط قوی دارد؛ در مقابل، مقاومت به metronidazole به‌تنهایی معمولاً مانع موفقیت درمان چهارتایی بیسموتِ بهینه‌شده نیست، اگر metronidazole با بیسموت و با دوز کافی مصرف شود.

**درمان اولیه در بزرگسالانِ درمان‌نشده:** اگر میزان مقاومت به clarithromycin بالا یا نامشخص است، رژیم چهارتایی بیسموتِ بهینه‌شده گزینهٔ تجربی ترجیحی است و برای افراد دارای آلرژی به پنی‌سیلین نیز قابل استفاده است.

این رژیم معمولاً شامل یک مهارکنندهٔ پمپ پروتون (PPI) با دوز استاندارد دو بار در روز، همراه با bismuth، tetracycline و metronidazole است؛ دورهٔ درمان ۱۰ تا ۱۴ روز است. نمونهٔ رژیم ۱۴روزه: bismuth subsalicylate به مقدار 300 یا 524 میلی‌گرم، یا bismuth subcitrate به مقدار 120 تا 300 میلی‌گرم، چهار بار در روز؛ tetracycline به مقدار 500 میلی‌گرم چهار بار در روز؛ و metronidazole به مقدار 500 میلی‌گرم سه یا چهار بار در روز. PPI باید ۳۰ تا ۶۰ دقیقه پیش از غذا مصرف شود و آنتی‌بیوتیک‌ها همراه غذا یا بلافاصله پس از آن مصرف شوند.

گزینهٔ ترکیبی Pylera برای ۱۰ روز است: سه کپسول، چهار بار در روز، همراه با PPI با دوز استاندارد، دو بار در روز. هر نوبت سه‌کپسولی Pylera حاوی bismuth subcitrate به مقدار 420 میلی‌گرم، metronidazole به مقدار 375 میلی‌گرم و tetracycline به مقدار 375 میلی‌گرم است.

در رژیم چهارتایی بیسموت، doxycycline را جایگزین tetracycline نکنید؛ این جایگزینی با کاهش موفقیت درمان همراه است. دوز کافی metronidazole، یعنی مجموعاً 1.5 تا 2 گرم در روز، و افزودن مقدار کافی بیسموت معمولاً می‌تواند اثر مقاومت آزمایشگاهی به metronidazole را جبران کند. در حساسیت به سالیسیلات، به‌جای bismuth subsalicylate از bismuth subcitrate استفاده می‌شود.

اگر clarithromycin در آزمایش حساس باشد، رژیم سه‌دارویی حاوی clarithromycin می‌تواند بر اساس جدول درمان اولیه مطرح شود؛ اما رژیم vonoprazan-amoxicillin-clarithromycin باید فقط برای سویه‌های دارای حساسیت مستند به clarithromycin به‌کار رود.

**عفونت پایدار پس از درمان و انتخاب بر اساس حساسیت:** در درمان نجات، رژیم باید آنتی‌بیوتیک‌هایی متفاوت از دوره‌های قبلی داشته باشد. اگر آزمون حساسیت در دسترس نیست، انتخاب را بر اساس رژیم‌های قبلی انجام می‌دهند و نباید رژیم‌های حاوی clarithromycin یا levofloxacin را بدون اثبات حساسیت سویه به همان داروها به‌کار برد.

در بیمار بدون آلرژی واقعی به پنی‌سیلین که قبلاً رژیم چهارتایی بیسموتِ بهینه‌شده گرفته است، گزینه‌های معمول شامل درمان سه‌دارویی rifabutin، درمان دوتایی vonoprazan-amoxicillin یا درمان دوتایی PPI با دوز بالا و amoxicillin است؛ مقاومت به
```

## سؤال: آسم + فشار خون بالا

### تحلیل ریشه‌ای
مقالهٔ اختصاصی joint-condition `Treatment of hypertension in asthma and COPD` در `title_condition_candidates` بود ولی در `_bind_scope`/`_choose_roots` به‌خاطر اولویت تگ‌ها وارد roots نمی‌شد.

### اصلاحات سیستمی
- `_joint_condition_article_ids` برای یافتن عنوان‌های دارای همهٔ شرایط فعال و اولویت‌دادن آن‌ها در `_choose_roots`
- تزریق `joint_ids` در preferred/preferred_roots و concept topics

### فاز ۱ — تگ/اسکوپ/ریشه (قبل) — `r58_asthma_htn.json` | status=ok elapsed_ms=18241.9
- conditions: `[{"name": "asthma", "status": "reported"}, {"name": "hypertension", "status": "reported"}]`
- objectives: `["comparison", "drug_therapy"]` | intent: `comparison`
- tag_queries: `["asthma", "hypertension", "asthma hypertension medication selection", "hypertension treatment with asthma", "asthma treatment", "hypertension treatment"]`
- roots (9):
  - 543 — Asthma in adolescents and adults: Evaluation and diagnosis
  - 527 — Initiating asthma therapy and monitoring in adolescents and adults
  - 551 — Treatment of severe asthma in adolescents and adults
  - 521 — Diagnosis and management of asthma in older adults
  - 535 — Role of viruses in wheezing and asthma: An overview
  - 94358 — Anesthesia for adult patients with asthma
  - 562 — Trigger control to enhance asthma management
  - 3852 — Overview of hypertension in adults
  - 3869 — Hypertension in adults: Initial management
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (قبل)
- search query: `Hypertension medication choice in adults with asthma` | passages: 54 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["543", "527", "551", "521", "535", "94358", "562", "3852", "3869"]`
- hierarchy: articles=1 subtrees=3 subtree_sections=3 paragraphs=18
- evidence_focus: mode=vector input=178 selected=22 tokens=16511→5536 off_scope=0
- selected_media: `4`
- admit: input=54 admitted=30 budget=4385 used=4361
- admitted passages (article | section | media | dose | chars):
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | Short-acting beta-agonists (SABAs) for quick relief, in low-risk patients | media=False | dose=False | 485
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | Short-acting beta-agonists (SABAs) for quick relief, in low-risk patients | media=False | dose=False | 515
  - 521 | Diagnosis and management of asthma in older adults | Pharmacologic management | media=False | dose=False | 428
  - 562 | Trigger control to enhance asthma management | MEDICATIONS | media=False | dose=False | 492
  - 3852 | Overview of hypertension in adults | Choice of initial antihypertensive agents | media=False | dose=False | 313
  - 3869 | Hypertension in adults: Initial management | Choice of drug in most patients | media=False | dose=False | 483
  - 3869 | Hypertension in adults: Initial management | Drug selection | media=False | dose=False | 209
  - 521 | Diagnosis and management of asthma in older adults | Pharmacologic management | media=False | dose=False | 736
  - 3852 | Overview of hypertension in adults | Choice of initial antihypertensive agents | media=False | dose=False | 265
  - 9255 | Chlorthalidone: Drug information | Dosing: Adult | media=False | dose=True | 459
  - 9255 | Chlorthalidone: Drug information | Dosing: Adult | media=False | dose=False | 409
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | Short-acting beta-agonists (SABAs) for quick relief, in low-risk patients | media=False | dose=False | 592
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | ASTHMA EDUCATION FOR PATIENTS INITIATING THERAPY | media=False | dose=False | 1085
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | OTHER MEDICATIONS | media=False | dose=False | 309
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | ASTHMA EDUCATION FOR PATIENTS INITIATING THERAPY | media=False | dose=False | 371
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | ASTHMA EDUCATION FOR PATIENTS INITIATING THERAPY | media=False | dose=False | 631
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | ASTHMA EDUCATION FOR PATIENTS INITIATING THERAPY | media=False | dose=False | 557
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | Short-acting beta-agonists (SABAs) for quick relief, in low-risk patients | media=False | dose=False | 518
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | Short-acting beta-agonists (SABAs) for quick relief, in low-risk patients | media=False | dose=False | 472
  - 521 | Diagnosis and management of asthma in older adults | Pharmacologic management | media=False | dose=False | 348
  - 3852 | Overview of hypertension in adults | Choice of initial antihypertensive agents | media=False | dose=False | 783
  - 562 | Trigger control to enhance asthma management | MEDICATIONS | media=False | dose=False | 277
  - 3869 | Hypertension in adults: Initial management | Comorbidities that influence drug choice | media=False | dose=False | 679
  - 527 | Initiating asthma therapy and monitoring in adolescents and adults | As-needed low-dose ICS-formoterol (step 2) | media=False | dose=False | 457
  - 8529 | Hydrochlorothiazide: Drug information | Dosing: Adult | media=False | dose=False | 494
  - 8529 | Hydrochlorothiazide: Drug information | Dosing: Adult | media=False | dose=True | 481
  - 3852 | Overview of hypertension in adults | Choice of initial antihypertensive agents | media=False | dose=False | 41
  - 562 | Trigger control to enhance asthma management | MEDICATIONS | media=False | dose=False | 434
  - 9255 | Chlorthalidone: Drug information | Dosing: Adult | media=False | dose=False | 186
  - 3852 | Overview of hypertension in adults | Choice of initial antihypertensive agents | media=False | dose=False | 87

### فاز ۳ — دوز/مونوگراف/جدول (قبل)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 2
  - 9255 | Dosing: Adult | 459 chars
  - 8529 | Dosing: Adult | 481 chars
- dose_validation: `{"expected": false, "covered": true, "missing": [], "drugs": [], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (قبل)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 18241.9
- output items: 10
  - article=None | Overview of hypertension in adults | Choice of initial antihypertensive agents
  - article=None | Overview of hypertension in adults | Choice of initial antihypertensive agents
  - article=None | Overview of hypertension in adults | Choice of initial antihypertensive agents
  - article=None | Overview of hypertension in adults | Choice of initial antihypertensive agents
  - article=None | Trigger control to enhance asthma management | MEDICATIONS
  - article=None | Trigger control to enhance asthma management | MEDICATIONS
  - article=None | Hypertension in adults: Initial management | Comorbidities that influence drug choice
  - article=None | Hypertension in adults: Initial management | Choice of drug in most patients
  - article=None | Chlorthalidone: Drug information | Dosing: Adult
  - article=None | Hydrochlorothiazide: Drug information | Dosing: Adult
- answer chars: 1537

### فاز ۱ — تگ/اسکوپ/ریشه (بعد) — `r58_final_asthma.json` | status=ok elapsed_ms=20538.6
- conditions: `[{"name": "asthma", "status": "reported"}, {"name": "hypertension", "status": "reported"}]`
- objectives: `["drug_therapy", "comparison"]` | intent: `drug_therapy`
- tag_queries: `["asthma", "hypertension", "asthma hypertension treatment", "hypertension treatment in asthma", "asthma treatment", "hypertension treatment"]`
- roots (9):
  - 3831 — Treatment of hypertension in asthma and COPD
  - 527 — Initiating asthma therapy and monitoring in adolescents and adults
  - 551 — Treatment of severe asthma in adolescents and adults
  - 535 — Role of viruses in wheezing and asthma: An overview
  - 94358 — Anesthesia for adult patients with asthma
  - 562 — Trigger control to enhance asthma management
  - 3869 — Hypertension in adults: Initial management
  - 3852 — Overview of hypertension in adults
  - 3830 — Management of severe asymptomatic hypertension (hypertensive urgencies) in adults
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (بعد)
- search query: `hypertension treatment choice in patients with asthma` | passages: 70 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["3831", "527", "551", "535", "94358", "562", "3869", "3852", "3830"]`
- hierarchy: articles=8 subtrees=24 subtree_sections=42 paragraphs=171
- evidence_focus: mode=vector input=250 selected=25 tokens=27592→6978 off_scope=0
- selected_media: `7`
- admit: input=70 admitted=12 budget=4226 used=4192
- admitted passages (article | section | media | dose | chars):
  - 3831 | Treatment of hypertension in asthma and COPD | SUMMARY | media=False | dose=False | 411
  - 551 | Treatment of severe asthma in adolescents and adults | Work-up and agent selection for those requiring oral glucocorticoids | media=False | dose=False | 495
  - 551 | Treatment of severe asthma in adolescents and adults | Work-up and agent selection for those requiring oral glucocorticoids | media=False | dose=True | 1167
  - 551 | Treatment of severe asthma in adolescents and adults | Work-up and agent selection for those requiring oral glucocorticoids | media=False | dose=False | 859
  - 562 | Trigger control to enhance asthma management | MEDICATIONS | media=False | dose=False | 451
  - 3869 | Hypertension in adults: Initial management | Drug selection | media=False | dose=False | 341
  - 3852 | Overview of hypertension in adults | Combination therapy | media=False | dose=False | 843
  - 3852 | Overview of hypertension in adults | Combination therapy | media=False | dose=False | 748
  - 3831 | Treatment of hypertension in asthma and COPD | Beta blocker properties | media=True | dose=True | 2826
  - 3869 | Hypertension in adults: Initial management | Preferred antihypertensive drugs available as single-pill combinations: Adult dosing* | media=True | dose=True | 3581
  - 3869 | Hypertension in adults: Initial management | Drug selection | media=False | dose=False | 558
  - 3831 | Treatment of hypertension in asthma and COPD | SUMMARY | media=False | dose=False | 317

### فاز ۳ — دوز/مونوگراف/جدول (بعد)
- admitted media/table passages: 2
  - 3831 | Treatment of hypertension in asthma and COPD | Beta blocker properties | 2826 chars
  - 3869 | Hypertension in adults: Initial management | Preferred antihypertensive drugs available as single-pill combinations: Adult dosing* | 3581 chars
- admitted passages containing dose numbers: 3
  - 551 | Work-up and agent selection for those requiring oral glucocorticoids | 1167 chars
  - 3831 | Beta blocker properties | 2826 chars
  - 3869 | Preferred antihypertensive drugs available as single-pill combinations: Adult dosing* | 3581 chars
- dose_validation: `{"expected": false, "covered": true, "missing": [], "drugs": [], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (بعد)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 20538.6
- output items: 7
  - article=None | Treatment of hypertension in asthma and COPD | SUMMARY
  - article=None | Hypertension in adults: Initial management | Drug selection
  - article=None | Hypertension in adults: Initial management | Drug selection
  - article=None | Overview of hypertension in adults | Combination therapy
  - article=None | Trigger control to enhance asthma management | MEDICATIONS
  - article=None | Treatment of hypertension in asthma and COPD | SUMMARY
  - article=None | Overview of hypertension in adults | Combination therapy
- answer chars: 1942
- excerpt matching «بتابلوکر»:
    > **ملاحظات دربارهٔ بتابلوکرها:** بتابلوکرهای غیرانتخابی می‌توانند جریان هوا را محدود کنند و اثر گشادکنندگی برونشِ بتا‌آگونیست‌های استنشاقی را کاهش دهند؛ بنابراین معمولاً در آسم از آن‌ها اجتناب می‌شود.
- excerpt matching «ACE»:
    > **گزینه‌های دارویی:** اگر فشار خون در مرحلهٔ ۲ باشد و دلیل مشخصی برای انتخاب گروه دیگری وجود نداشته باشد، ترکیب یک مهارکنندهٔ ACE یا ARB با مسدودکنندهٔ کانال کلسیم دی‌هیدروپیریدینی، گزینهٔ ترجیحی برای شروع درمان است.
- excerpt matching «کانال کلسیم»:
    > **گزینه‌های دارویی:** اگر فشار خون در مرحلهٔ ۲ باشد و دلیل مشخصی برای انتخاب گروه دیگری وجود نداشته باشد، ترکیب یک مهارکنندهٔ ACE یا ARB با مسدودکنندهٔ کانال کلسیم دی‌هیدروپیریدینی، گزینهٔ ترجیحی برای شروع درمان است.

### فاز ۵ — بازترِیس نهایی و جمع‌بندی
- بازترِیس با کد نهایی: status=ok elapsed_ms=20538.6 | status نهایی: `answered`
- تست‌های مرتبط: تغییرات این مورد در تست‌های `apps.ai_retrieval.test_retrieval`, `apps.ai_retrieval.test_media`, `apps.ai_lab.test_hybrid_agent` پوشش داده شده‌اند.

### پاسخ نهایی کامل (بعد) — گزیدهٔ ابتدایی
```text
**نتیجهٔ کلی:** در آسم و فشار خون بالا، درمان فشار خون عموماً مانند افراد بدون آسم انتخاب می‌شود؛ اما باید اثر احتمالی داروهای ضدفشارخون بر راه‌های هوایی و متابولیسم را در نظر گرفت.

**گزینه‌های دارویی:** اگر فشار خون در مرحلهٔ ۲ باشد و دلیل مشخصی برای انتخاب گروه دیگری وجود نداشته باشد، ترکیب یک مهارکنندهٔ ACE یا ARB با مسدودکنندهٔ کانال کلسیم دی‌هیدروپیریدینی، گزینهٔ ترجیحی برای شروع درمان است.

ترکیب مهارکنندهٔ ACE یا ARB با یک دیورتیک تیازیدی نیز جایگزین معقولی است؛ به‌ویژه در افرادی که از این گروه دارویی برای مشکلاتی مانند ادم، پوکی استخوان یا سنگ کلیهٔ کلسیمی همراه با افزایش دفع کلسیم در ادرار سود می‌برند.

اگر فشار خون با دو داروی ضدفشارخون کنترل نشود، درمان توصیه‌شده شامل ACE inhibitor یا ARB همراه با مسدودکنندهٔ طولانی‌اثر کانال کلسیم دی‌هیدروپیریدینی و دیورتیک شبه‌تیازیدی است.

**ملاحظات دربارهٔ بتابلوکرها:** بتابلوکرهای غیرانتخابی می‌توانند جریان هوا را محدود کنند و اثر گشادکنندگی برونشِ بتا‌آگونیست‌های استنشاقی را کاهش دهند؛ بنابراین معمولاً در آسم از آن‌ها اجتناب می‌شود.

بتابلوکرهای انتخابی‌تر برای گیرندهٔ بتا-۱ ظاهراً اثر ریوی خفیف‌تری دارند، اما در آسم همچنان باید با احتیاط مصرف شوند؛ این احتیاط به‌ویژه در انسداد شدید یا عملکرد پایه‌ای به‌شدت کاهش‌یافتهٔ ریه اهمیت دارد.

**اگر درمان نیاز به تشدید داشته باشد:** در صورت تورم پا و تحمل‌نکردن مسدودکنندهٔ طولانی‌اثر کانال کلسیم دی‌هیدروپیریدینی، می‌توان verapamil یا diltiazem را جایگزین کرد. اگر دیورتیک شبه‌تیازیدی تحمل نشود، منع مصرف داشته باشد یا فشار خون با دوز معقول آن همچنان بالا بماند، می‌توان spironolactone یا eplerenone را در نظر گرفت؛ در بیماری پیشرفتهٔ مزمن کلیه یا احتباس مایعات، افزودن دیورتیک لوپ ممکن است مفید باشد.

اگر گروه‌های دارویی یادشده به‌دلیل عدم تحمل یا منع مصرف قابل استفاده نباشند، بتابلوکر، مسدودکنندهٔ آلفای محیطی یا گشادکنندهٔ مستقیم عروق گزینه‌های دیگری هستند؛ بااین‌حال، ملاحظات احتیاطی بتابلوکرها در آسم همچنان برقرار است. همچنین معمولاً باید از مصرف هم‌زمان بتابلوکر و مسدودکنندهٔ غیردی‌هیدروپیریدینی کانال کلسیم پرهیز کرد.
```

## سؤال: جدول مقایسهٔ داروهای ضدانعقاد خوراکی

### تحلیل ریشه‌ای
دو نقص: (۱) `TABLE_READING` واژهٔ «مقایسه» را در «جدول مقایسه» به‌اشتباه reading request می‌دید (unit test در `test_media.py` این را پوشش می‌دهد؛ ترِیس‌های ذخیره‌شده همگی بعد از این اصلاح گرفته شده‌اند و مسیر reading را نشان نمی‌دهند)؛ (۲) مسیر resource lookup فقط به planner مدل تکیه داشت و اگر planner `requests:[]` برمی‌گرداند پاسخ به پاراگراف‌های توضیحی می‌افتاد.

### اصلاحات سیستمی
- اصلاح regex `TABLE_READING` به افعال خواندن/تحلیل تا درخواست صرفاً «جدول را نشان بده» reading محسوب نشود
- fallback قطعی در `resource_lookup.plan` برای درخواست صریح media وقتی planner خالی برمی‌گرداند (kind از `requested_types`)

### فاز ۱ — تگ/اسکوپ/ریشه (قبل) — `r58_anticoag_table.json` | status=ok elapsed_ms=22388.0
- N/A — این مسیر از resource lookup مستقیم (result_type=resources) رفته و وارد stage scope_bind نشده است.

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (قبل)
- N/A — در مسیر resources، retrieval متنی/hierarchy اجرا نمی‌شود؛ انتخاب جدول در resource_lookup/media انجام می‌شود.

### فاز ۳ — دوز/مونوگراف/جدول (قبل)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 0

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (قبل)
- status: answered | lookup_kind: resources | coverage: None | elapsed_ms: 22388.0
- output items: 1
  - table | Venous thromboembolism: Anticoagulation after initial management | Advantages and disadvantages of oral anticoagulants (warfarin versus direct oral anticoagulants)
- answer chars: 0

### فاز ۱ — تگ/اسکوپ/ریشه (بعد) — `r58_final_anticoag.json` | status=ok elapsed_ms=19347.4
- N/A — این مسیر از resource lookup مستقیم (result_type=resources) رفته و وارد stage scope_bind نشده است.

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (بعد)
- N/A — در مسیر resources، retrieval متنی/hierarchy اجرا نمی‌شود؛ انتخاب جدول در resource_lookup/media انجام می‌شود.

### فاز ۳ — دوز/مونوگراف/جدول (بعد)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 0

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (بعد)
- status: answered | lookup_kind: resources | coverage: None | elapsed_ms: 19347.4
- output items: 2
  - table | Venous thromboembolism: Anticoagulation after initial management | Advantages and disadvantages of oral anticoagulants (warfarin versus direct oral anticoagulants)
  - table | Atrial fibrillation in adults: Selection of candidates for long-term anticoagulation | Trials comparing direct oral anticoagulants versus warfarin in atrial fibrillation
- answer chars: 0

### فاز ۵ — بازترِیس نهایی و جمع‌بندی
- بازترِیس با کد نهایی: status=ok elapsed_ms=19347.4 | status نهایی: `answered`
- تست‌های مرتبط: تغییرات این مورد در تست‌های `apps.ai_retrieval.test_retrieval`, `apps.ai_retrieval.test_media`, `apps.ai_lab.test_hybrid_agent` پوشش داده شده‌اند.

## سؤال: حمله حاد میگرن شدید — خطای PROVIDER_STREAM_INCOMPLETE

### تحلیل ریشه‌ای
خطا در لایهٔ provider بود، نه بازیابی: در لاگ خام SSE (`/tmp/stream_debug.log`)، استریم upstream پیش از `finish_reason`/`[DONE]` بسته شد (همهٔ eventها `finish=[None]` و بدون `[DONE]`). parser سخت‌گیر `streaming.py` همین را `PROVIDER_STREAM_INCOMPLETE` می‌کند (تست `test_wrong_model_incomplete_stream_and_truncation_are_never_replayed` هم عمداً replay کامل پاسخ ناقص را رد می‌کند). در ۴ اجرای بعدی همان سؤال استریم سالم بود و `stages` فقط `planning` و `answering` داشت (بدون retry)؛ بنابراین خطای گذرای provider است. هم fallback غیراستریمی و هم retry موقت حذف شدند تا خطا پنهان نشود و ترِیس/خطای provider شفاف بماند.

### اصلاحات سیستمی
- تشخیص ریشه‌ای با لاگ خام SSE (بدون تغییر در پارسر؛ قطع/تغییر parser برای پنهان‌کردن خطا انجام نشد)
- حذف fallback غیراستریمی و حذف retry موقت؛ خطای provider باید صریح بماند نه اینکه با تلاش مجدد/تغییر مسیر پنهان شود
- بازترِیس کامل همان سؤال با کد نهایی چند بار موفق بود و پاسخ کامل با دوزهای واقعی تولید شد

### فاز ۱ — تگ/اسکوپ/ریشه (قبل) — `r58_migraine.json` | status=error elapsed_ms=30844.8
- conditions: `[{"name": "severe migraine", "status": "reported"}]`
- objectives: `["drug_therapy", "treatment", "dose"]` | intent: `drug_therapy`
- tag_queries: `["migraine", "severe migraine", "acute migraine treatment"]`
- roots (9):
  - 3347 — Acute treatment of migraine in adults
  - 14112 — Hemiplegic migraine
  - 5441 — Estrogen-associated migraine headache, including menstrual migraine
  - 3345 — Preventive treatment of episodic migraine in adults
  - 3349 — Evaluation of headache in adults
  - 287 — Evaluation of the adult with nontraumatic headache in the emergency department
  - 3341 — Medication overuse headache: Treatment and prognosis
  - 3337 — Chronic migraine
  - 3352 — Migraine with brainstem aura
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (قبل)
- search query: `Acute treatment of severe migraine in adults` | passages: 66 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["3347", "14112", "5441", "3345", "3349", "287", "3341", "3337", "3352"]`
- hierarchy: articles=1 subtrees=3 subtree_sections=9 paragraphs=52
- evidence_focus: mode=vector input=159 selected=15 tokens=14789→4958 off_scope=0
- selected_media: `3`
- admit: input=66 admitted=32 budget=4487 used=4455
- admitted passages (article | section | media | dose | chars):
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 188
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 470
  - 3341 | Medication overuse headache: Treatment and prognosis | Clinical setting | media=False | dose=False | 300
  - 3347 | Acute treatment of migraine in adults | Status migrainosus | media=False | dose=False | 492
  - 9642 | Metoclopramide: Drug information | Dosing: Adult | media=False | dose=True | 148
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 216
  - 3347 | Acute treatment of migraine in adults | APPROACH TO TREATMENT | media=False | dose=True | 1098
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 500
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 447
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 156
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 130
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 24
  - 9642 | Metoclopramide: Drug information | Dosing: Adult | media=False | dose=False | 240
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=True | 144
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 187
  - 10233 | Zolmitriptan: Drug information | Dosing: Adult | media=False | dose=True | 264
  - 10233 | Zolmitriptan: Drug information | Dosing: Adult | media=False | dose=True | 285
  - 3347 | Acute treatment of migraine in adults | Moderate to severe attacks | media=False | dose=False | 831
  - 10233 | Zolmitriptan: Drug information | Dosing: Adult | media=False | dose=False | 382
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 62
  - 3347 | Acute treatment of migraine in adults | ABORTIVE THERAPY PLUS PARENTERAL DEXAMETHASONE | media=False | dose=True | 993
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 149
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 63
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 544
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 524
  - 3347 | Acute treatment of migraine in adults | Status migrainosus | media=False | dose=False | 707
  - 3347 | Acute treatment of migraine in adults | Variable attacks | media=False | dose=False | 447
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 595
  - 3347 | Acute treatment of migraine in adults | APPROACH TO TREATMENT | media=False | dose=False | 135
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 164
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=False | 295
  - 3347 | Acute treatment of migraine in adults | Status migrainosus | media=False | dose=False | 145

### فاز ۳ — دوز/مونوگراف/جدول (قبل)
- admitted media/table passages: 0
- admitted passages containing dose numbers: 13
  - 9642 | Dosing: Adult | 148 chars
  - 3347 | Emergency settings | 216 chars
  - 3347 | APPROACH TO TREATMENT | 1098 chars
  - 3347 | Emergency settings | 500 chars
  - 3347 | Emergency settings | 130 chars
  - 3347 | Emergency settings | 24 chars
  - 3347 | SUMMARY AND RECOMMENDATIONS | 144 chars
  - 3347 | Emergency settings | 187 chars
  - 10233 | Dosing: Adult | 264 chars
  - 10233 | Dosing: Adult | 285 chars
  - 3347 | Emergency settings | 62 chars
  - 3347 | ABORTIVE THERAPY PLUS PARENTERAL DEXAMETHASONE | 993 chars

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (قبل)
- status: error | elapsed_ms: 30844.8 | error: ProviderError:PROVIDER_STREAM_INCOMPLETE

### فاز ۱ — تگ/اسکوپ/ریشه (بعد) — `r58_final_migraine.json` | status=ok elapsed_ms=21317.9
- conditions: `[{"name": "severe migraine", "status": "reported"}]`
- objectives: `["drug_therapy", "treatment"]` | intent: `drug_therapy`
- tag_queries: `["migraine", "severe migraine", "acute migraine treatment"]`
- roots (9):
  - 3347 — Acute treatment of migraine in adults
  - 14112 — Hemiplegic migraine
  - 5441 — Estrogen-associated migraine headache, including menstrual migraine
  - 3345 — Preventive treatment of episodic migraine in adults
  - 3349 — Evaluation of headache in adults
  - 287 — Evaluation of the adult with nontraumatic headache in the emergency department
  - 3341 — Medication overuse headache: Treatment and prognosis
  - 3337 — Chronic migraine
  - 3352 — Migraine with brainstem aura
- scope state: initial_fallback=False rebound=False rebind_reason='' replaced_roots=[]

### فاز ۲ — قفل کانال‌ها و انتخاب روی اسکوپ (بعد)
- search query: `Adult acute treatment of severe migraine` | passages: 60 | engine: hybrid | score_mode: cosine | degraded: None
- lexical_scoped=True | scope_violation_count=0 | scope_filtered_candidates=0 | scope_fallback=False stage= reason=
- semantic_source_ids: `["3347", "14112", "5441", "3345", "3349", "287", "3341", "3337", "3352"]`
- hierarchy: articles=8 subtrees=24 subtree_sections=44 paragraphs=329
- evidence_focus: mode=vector input=419 selected=14 tokens=32585→4618 off_scope=0
- selected_media: `4`
- admit: input=60 admitted=12 budget=4334 used=4300
- admitted passages (article | section | media | dose | chars):
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 222
  - 3347 | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS | media=False | dose=False | 595
  - 14112 | Hemiplegic migraine | Acute management of severe attacks | media=False | dose=True | 1063
  - 287 | Evaluation of the adult with nontraumatic headache in the emergency department | TREATMENT OF PAIN FROM UNDIFFERENTIATED HEADACHE IN THE EMERGENCY DEPARTMENT | media=False | dose=False | 489
  - 3341 | Medication overuse headache: Treatment and prognosis | Clinical setting | media=False | dose=False | 300
  - 3347 | Acute treatment of migraine in adults | Status migrainosus | media=False | dose=False | 492
  - 3347 | Acute treatment of migraine in adults | Nonsteroidal antiinflammatory drugs (NSAIDs) and acetaminophen (paracetamol): Usual oral dosing for adults with pain or inflammation and selected characteristics | media=True | dose=True | 9183
  - 9642 | Metoclopramide: Drug information | Dosing: Adult | media=False | dose=True | 148
  - 3347 | Acute treatment of migraine in adults | APPROACH TO TREATMENT | media=False | dose=True | 1098
  - 9642 | Metoclopramide: Drug information | Dosing: Adult | media=False | dose=False | 240
  - 3347 | Acute treatment of migraine in adults | Emergency settings | media=False | dose=True | 63
  - 3347 | Acute treatment of migraine in adults | APPROACH TO TREATMENT | media=False | dose=False | 135

### فاز ۳ — دوز/مونوگراف/جدول (بعد)
- admitted media/table passages: 1
  - 3347 | Acute treatment of migraine in adults | Nonsteroidal antiinflammatory drugs (NSAIDs) and acetaminophen (paracetamol): Usual oral dosing for adults with pain or inflammation and selected characteristics | 9183 chars
- admitted passages containing dose numbers: 5
  - 14112 | Acute management of severe attacks | 1063 chars
  - 3347 | Nonsteroidal antiinflammatory drugs (NSAIDs) and acetaminophen (paracetamol): Usual oral dosing for adults with pain or inflammation and selected characteristics | 9183 chars
  - 9642 | Dosing: Adult | 148 chars
  - 3347 | APPROACH TO TREATMENT | 1098 chars
  - 3347 | Emergency settings | 63 chars
- dose_validation: `{"expected": false, "covered": true, "missing": [], "drugs": [], "repair": {"attempted": false, "succeeded": null, "missing": []}}`

### فاز ۴ — سلسله‌مراتب/فوکوس/خروجی نهایی (بعد)
- status: answered | lookup_kind: topic | coverage: [] | elapsed_ms: 21317.9
- output items: 7
  - article=None | Acute treatment of migraine in adults | SUMMARY AND RECOMMENDATIONS
  - article=None | Acute treatment of migraine in adults | Emergency settings
  - article=None | Metoclopramide: Drug information | Dosing: Adult
  - article=None | Acute treatment of migraine in adults | APPROACH TO TREATMENT
  - article=None | Acute treatment of migraine in adults | Status migrainosus
  - article=None | Acute treatment of migraine in adults | APPROACH TO TREATMENT
  - article=None | Metoclopramide: Drug information | Dosing: Adult
- answer chars: 1600
- excerpt matching «تریپتان»:
    > **نتیجهٔ کلی:** برای حملهٔ حاد متوسط تا شدید میگرن، درمان اختصاصیِ ترجیحی یک تریپتان است؛ می‌توان آن را به‌تنهایی یا همراه یک مسکن غیراپیوئیدی، مانند naproxen sodium، به‌کار برد. ترکیب تریپتان و مسکن غیراپیوئیدی معمولاً از هرکدام به‌تنهایی مؤثرتر است.
- excerpt matching «sumatriptan»:
    > - برای حملهٔ شدید، در محیط اورژانس یکی از گزینه‌های خط اول، تزریق زیرجلدی Sumatriptan با دوز 6 mg است.

### فاز ۵ — بازترِیس نهایی و جمع‌بندی
- بازترِیس با کد نهایی: status=ok elapsed_ms=21317.9 | status نهایی: `answered`
- تست‌های مرتبط: تغییرات این مورد در تست‌های `apps.ai_retrieval.test_retrieval`, `apps.ai_retrieval.test_media`, `apps.ai_lab.test_hybrid_agent` پوشش داده شده‌اند.

### پاسخ نهایی کامل (بعد) — گزیدهٔ ابتدایی
```text
**نتیجهٔ کلی:** برای حملهٔ حاد متوسط تا شدید میگرن، درمان اختصاصیِ ترجیحی یک تریپتان است؛ می‌توان آن را به‌تنهایی یا همراه یک مسکن غیراپیوئیدی، مانند naproxen sodium، به‌کار برد. ترکیب تریپتان و مسکن غیراپیوئیدی معمولاً از هرکدام به‌تنهایی مؤثرتر است.

**گزینه‌های دارویی و دوزهای گزارش‌شده:**

- برای حملهٔ شدید، در محیط اورژانس یکی از گزینه‌های خط اول، تزریق زیرجلدی Sumatriptan با دوز 6 mg است.

- برای metoclopramide، دوز تک‌نوبتی بزرگسالان 10 mg از راه وریدی (ترجیحی)، عضلانی، خوراکی یا زیرجلدی گزارش شده است؛ در میگرن همراه با تهوع و استفراغ شدید، برخی متخصصان دوز را به 20 mg افزایش می‌دهند.

- در یک راهبرد درمانی مطالعه‌شده، aspirin با دوز 800 تا 1000 mg همراه metoclopramide با دوز 20 mg به‌عنوان درمان اولیهٔ حمله به‌کار رفت و در صورت پاسخ‌ندادن پس از دو ساعت، درمان به zolmitriptan با دوز 2.5 mg ارتقا یافت. در راهبرد دیگری، aspirin با دوز 800 تا 1000 mg همراه metoclopramide با دوز 10 mg ابتدا داده شد و در صورت پاسخ ناکافی به دست‌کم دو مورد از سه حملهٔ نخست، حمله‌های بعدی با zolmitriptan با دوز 2.5 mg درمان شدند. این‌ها رژیم‌های مطالعه‌شده‌اند، نه الزاماً نسخهٔ مناسب برای هر فرد.

**ملاحظات و محدودیت‌ها:**

- در صورت تداوم ناتوان‌کنندهٔ علائم با وجود درمان اولیه، ممکن است تکرار دوز یا بستری لازم شود؛ تریپتان را نباید تا 24 ساعت پس از مصرف تریپتان دیگری یا ergotamine مصرف کرد.

- برای حمله‌هایی که به درمان‌های دیگر خوب پاسخ نمی‌دهند، می‌توان داروی نجاتی را در نظر گرفت که بیمار بتواند خودش مصرف کند.

- برای پیشگیری از akathisia و واکنش‌های دیستونیک حاد هنگام مصرف metoclopramide، پیش‌درمانی با diphenhydramine پیشنهاد شده است؛ تجویز وریدی metoclopramide ممکن است اثربخش‌تر باشد.
```

### فاز ۵ — تست، بازترِیس، مستندات و کامیت

- تست‌های متمرکز روی تغییرات (rerank/joint condition/generic tag/table media/dose alias) اجرا و پاس شدند.
- تست کامل سه اپ `apps.ai_lab apps.ai_retrieval apps.uptodate` روی کد نهایی (بدون retry): **678/678 OK** (127 ثانیه)؛ تست‌های متمرکز پس از پاک‌سازی نهایی: **89/89 OK**.
- بازترِیس همهٔ پنج سؤال با کد نهایی انجام شد؛ خلاصهٔ وضعیت:
  - عفونت ادراری بدون عارضه — انتخاب آنتی‌بیوتیک: status=ok elapsed_ms=27626.2
  - هلیکوباکتر پیلوری با توجه به مقاومت دارویی: status=ok elapsed_ms=28171.0
  - آسم + فشار خون بالا: status=ok elapsed_ms=20538.6
  - جدول مقایسهٔ داروهای ضدانعقاد خوراکی: status=ok elapsed_ms=19347.4
  - حمله حاد میگرن شدید — خطای PROVIDER_STREAM_INCOMPLETE: status=ok elapsed_ms=21317.9
