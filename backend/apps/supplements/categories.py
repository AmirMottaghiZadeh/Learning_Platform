"""Taxonomy for the supplement and herbal stores.

Supplements use the conventional categories already present in the snapshot
(``supp_ingredient.category``). Herbal monographs all share the single
``botanical`` category, so their shelf is derived from the monograph's own
stated uses with the ordered rules below: the first rule that matches wins,
which keeps a sedative that also mentions inflammation on the sleep shelf
rather than the antioxidant one.
"""

SUPPLEMENT_CATEGORIES = [
    ("vitamin", "ویتامین‌ها", "Vitamins"),
    ("mineral", "مواد معدنی", "Minerals"),
    ("amino_acid", "آمینواسیدها", "Amino acids"),
    ("fatty_acid", "اسیدهای چرب", "Fatty acids"),
    ("enzyme", "آنزیم‌ها", "Enzymes"),
    ("probiotic", "پروبیوتیک‌ها", "Probiotics"),
    ("product_category", "دستهٔ محصول", "Product category"),
    ("other_supplement", "سایر مکمل‌ها", "Other supplements"),
]

HERBAL_CATEGORIES = [
    ("calm", "آرام‌بخش و خواب", "Calm and sleep"),
    ("cardiovascular", "قلب و عروق", "Heart and circulation"),
    ("glycemic", "قند خون", "Blood sugar"),
    ("digestive", "گوارش", "Digestion"),
    ("liver", "کبد و صفرا", "Liver and bile"),
    ("immune", "ایمنی و عفونت", "Immunity and infection"),
    ("respiratory", "تنفس", "Respiratory"),
    ("urinary", "کلیه و مجاری ادرار", "Kidney and urinary"),
    ("weight", "وزن و متابولیسم", "Weight and metabolism"),
    ("skin", "پوست و مو", "Skin and hair"),
    ("women", "سلامت زنان", "Women's health"),
    ("men", "سلامت مردان", "Men's health"),
    ("bones", "استخوان و مفاصل", "Bones and joints"),
    ("eye", "چشم و بینایی", "Eye and vision"),
    ("energy", "انرژی و آداپتوژن", "Energy and adaptogens"),
    ("antioxidant", "آنتی‌اکسیدان و ضدالتهاب", "Antioxidant and anti-inflammatory"),
    ("other", "سایر", "Other"),
]

# Ordered: specific uses first, the catch-all antioxidant line last.
HERBAL_RULES = [
    ("calm", ("خواب", "بی‌خوابی", "آرام", "اضطراب", "استرس", "sleep", "insomnia", "anxiet", "calm", "sedat", "stress")),
    ("cardiovascular", ("کلسترول", "فشار خون", "قلب", "عروق", "cholesterol", "blood pressure", "cardiovascular", "heart", "triglycerid")),
    ("glycemic", ("قند خون", "دیابت", "گلوکز", "blood sugar", "glucose", "diabet", "insulin")),
    ("digestive", ("هضم", "گوارش", "نفخ", "یبوست", "اسهال", "معده", "تهوع", "digest", "nausea", "constipation", "diarrhea", "stomach", "bloat", "appetite")),
    ("liver", ("کبد", "صفرا", "liver", "bile", "hepat")),
    ("immune", ("ایمنی", "سرماخوردگی", "عفونت", "immune", "cold", "infection", "antiviral", "antibacterial")),
    ("respiratory", ("تنفس", "سرفه", "برونش", "respiratory", "cough", "bronch", "asthma", "expectorant")),
    ("urinary", ("ادرار", "کلیه", "مثانه", "سنگ کلیه", "urinary", "kidney", "bladder", "diuretic")),
    ("weight", ("وزن", "چاقی", "متابولیسم", "weight", "obes", "metabolis")),
    ("skin", ("پوست", "موی", "ناخن", "skin", "hair", "nail", "wound")),
    ("women", ("قاعدگی", "یائسگی", "بارداری", "menstrual", "menopaus", "pregnan", "women's health", "lactation")),
    ("men", ("پروستات", "prostate", "men's health", "testosteron")),
    ("bones", ("استخوان", "مفصل", "bone", "joint", "osteoporo", "arthrit")),
    ("eye", ("چشم", "بینایی", "eye", "vision", "macular", "retina")),
    ("energy", ("انرژی", "خستگی", "آداپتوژن", "energy", "fatigue", "adaptogen", "stamina", "endurance")),
    ("antioxidant", ("آنتی‌اکسیدان", "ضدالتهاب", "antioxidant", "anti-inflammatory", "inflammat", "free radical")),
]


def herbal_category(uses_fa, uses_en):
    """The shelf a herbal monograph belongs to, from its own stated uses."""
    text = f"{uses_fa or ''} {uses_en or ''}".casefold()
    for key, keywords in HERBAL_RULES:
        if any(keyword in text for keyword in keywords):
            return key
    return "other"
