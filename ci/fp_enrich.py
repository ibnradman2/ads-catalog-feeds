# -*- coding: utf-8 -*-
"""إثراء ملف جوجل: التصنيف والتسميات المخصصة وسعر الوحدة وتنقية الوصف وصورة Merchant (من catalog_feed_proxy)."""
import json, os, re
import xml.etree.ElementTree as ET
from fp_clean import G, _num

# إثراء ملف جوجل (البند P-asal-merchant-005، البنود M-06 وM-07 وM-08 من خطة Merchant Center):
# تصنيف جوجل، والتسميات المخصصة 0..3، وسعر الوحدة. الحقل الموجود في ملف سلة لا يُستبدل.
# العائلة تُعرف من العنوان ونوع المنتج معًا، وأول قاعدة تنطبق هي المعتمدة؛ ترتيبها مقصود.
FAMILIES = [
    ("هدايا", 136, r"بوكس|هدية|اهداء|إهداء|تشكيلة"),
    ("زعفران", 1529, r"زعفران"),
    ("هيل", 1529, r"هيل"),
    ("بن وقهوة", 1868, r"(?:^|\s)بن(?:\s|$)|قهوة|باشنفر|هرري"),
    ("مانوكا", 4947, r"مانوكا"),
    ("مشروب عسل", 4947, r"مشروب"),
    ("خلطات العسل", 4947, r"خلطة"),
    ("مجرى أبيض", 4947, r"مجرى|مرديسيا"),
    ("سدر", 4947, r"سدر"),
    ("طلح", 4947, r"طلح"),
    ("سمرة", 4947, r"سمرة"),
    ("زهور", 4947, r"(?:عسل|شمع).*(?:زهور|زهرة|برسيم)"),
    ("مشتقات النحل", 422, r"حبوب (?:ال)?لقاح|غذاء (?:ال)?ملكات|عكبر|طلع (?:ال)?نخ"),
    ("عناية بالبشرة", 567, r"كريم"),
    ("عسل آخر", 4947, r"عسل|شمع"),
    ("تمور", 6812, r"تمر|تمور|عجوة|ضميد|خلاص"),
    ("فواكه مجففة", 1755, r"زبيب|مجفف|مشمش|(?:^|\s)تين"),
    ("مكسرات وبذور", 433, r"مكسرات|لوز|كاجو|فستق|جوز|بندق|بذور|كتان|قطونة|(?:^|\s)شيا|حلبة"),
    ("سمن", 5827, r"سمن"),
    ("زيوت", 2126, r"زيت"),
    ("خل", 2140, r"(?:^|\s)خل(?:\s|$)"),
    ("طحينة", 4692, r"طحينة|طحينية"),
    ("دقيق", 2775, r"دقيق|تلبينة|شعير"),
    ("منقوعات", 2073, r"بابونج|كركديه|يانسون|مرمية|شاي|ماتشا"),
    ("بهارات وأعشاب", 1529, r"بهارات|كمون|فلفل|كركم|قرفة|قرنفل|زنجبيل|شمر|زعتر|نخوة|صمغ|اكليل|إكليل"
                            r"|(?:^|\s)(?:ال)?مُ?رة|أعشاب|عشبة|جنسنج|جنسج|حبة البركة|قسط|مشاط"),
]
FAMILIES = [(n, c, re.compile(p)) for n, c, p in FAMILIES]
SEASONS = [("اليوم الوطني", r"الوطني"), ("يوم التأسيس", r"التأسيس"), ("رمضان", r"رمضان"),
           ("العيد", r"(?:^|\s)(?:ال)?عيد"), ("الشتاء", r"الشتاء|شتوي")]
SEASONS = [(n, re.compile(p)) for n, p in SEASONS]
# شريحة الأداء من نقرات Merchant Center في 30 يومًا (يبنيها dashboard\feed_labels_build.py).
# الرموز محايدة لأن الملف منشور للعموم: أ = نصف النقرات الأول، ب = حتى 80%، ج = الباقي، د = بلا نقرات.
_LBL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "feed_labels.json")
# المتاجر التي تعتمد خدمة شحنها في Merchant على الوسم shipping_label=free، ونمط العنوان الذي يعني شحنًا مجانيًّا.
# عريش (P-areesh-merchant-007): تحققنا من 317 طلبًا بين 22 و28 سبتمبر 2026 أن عروض اليوم الوطني
# وما في اسمه «شحن مجاني» إجمالي طلبها = سعرها، أي بلا شحن.
FREE_SHIP_STORES = {"hayala": re.compile(r"شحن مجاني"),
                    "areesh": re.compile(r"عرض اليوم الوطني|شحن مجاني")}
PERF_TIERS = json.load(open(_LBL, encoding="utf-8")).get("stores", {}) if os.path.exists(_LBL) else {}
UNIT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(كيلوجرام|كيلو|كجم|كغ|غرام|جرام|جم|غ)(?![ء-ي])")
COUNT_RE = re.compile(r"\d+\s*(?:عبوات|عبوة|علب|علبة|حبات|أكياس|كيس|برطمانات|قطع)|عبوتان|عبوتين|[+×x]|مجان")


def _text(it, tag):
    e = it.find(G + tag)
    if e is None:
        e = it.find(tag)
    return (e.text or "").strip() if e is not None else ""


GIFT_RE = re.compile(r"هدي[ةه]")
WEIGHT_WORD = re.compile(r"كيلو|كجم|كغ|غرام|جرام|(?:^|[\s\d])جم")
# التجربة قبل التعميم (2026-12-22): التصنيف الجديد لخمسة منتجات من إنصاف حتى يحكم جوجل وسناب. None = كل المنتجات.
CATEGORY_TRIAL = {"insaf": {"1659176580", "1419760550", "423215357", "1041174705", "2048957687"}}


def in_trial(store, pid):
    return CATEGORY_TRIAL is None or pid in CATEGORY_TRIAL.get(store, ())


def core_title(title):
    """العنوان بلا جزء الهدية: «6 كيلو عسل سدر + هدية حبوب اللقاح» يصير «6 كيلو عسل سدر».
    كانت كلمة «هدية» تجعل عروض العسل «سلال هدايا» عند جوجل لا عسلًا (2026-12-22)."""
    return "+".join(p for p in title.split("+") if not GIFT_RE.search(p)).strip() or title


# قواعد التصنيف وحده. لا تدخل FAMILIES لأن تحسين العناوين يقرؤها، والعنوان لا يتغيّر هنا.
BEFORE = [("مكسرات وبذور", 433, re.compile(r"^\s*مكسرات(?! بالعسل)")),      # «مكسرات مشكلة (خلطة تمر…)» ليست خلطة عسل
          ("بن وقهوة", 1868, re.compile(r"^\s*قهوة")),                        # «قهوة الشاذلية … والهيل والزعفران» قهوة لا زعفران
          ("بهارات وأعشاب", 1529, re.compile(r"^\s*خلاصة|(?:^|\s)لبان|قشر رمان")),    # «خلاصة الحلبة» كانت تمورًا بسبب «خلاص»، واللبان مكسرات
          ("أخرى", 3999, re.compile(r"^\s*نجر"))]                            # «نجر زعفران» هاون (أدوات المطبخ) لا بهار
AFTER = [("بهارات وأعشاب", 4611, re.compile(r"(?:^|\s)ملح(?:\s|$)")),
         ("بهارات وأعشاب", 1529, re.compile(r"مورينجا|عرق سوس"))]


def _family_of(text, rules=None):
    return next(((name, cat) for name, cat, rx in rules or BEFORE + FAMILIES + AFTER if rx.search(text)), None)


def family(it):
    """(العائلة، رقم تصنيف جوجل) من عنوان المنتج بلا هديته. ويُسأل نوعه إن لم يكفِ العنوان، أو قال «عسل» بلا صنفه."""
    first = _family_of(core_title(_text(it, "title")))
    if first and first[0] != "عسل آخر":
        return first
    kind = _family_of(_text(it, "product_type"))
    if first and (not kind or kind[1] != first[1]):
        return first
    return kind or ("أخرى", None)


def add_category(items, store):
    """تصنيف جوجل في ملفي سناب وميتا: كان غائبًا، فحذّر سناب من كل منتجاتنا (INVALID_GOOGLE_PRODUCT_CATEGORY)."""
    n = 0
    for it in items:
        cat = family(it)[1] if in_trial(store, _text(it, "id")) else None
        if cat and it.find(G + "google_product_category") is None:
            ET.SubElement(it, G + "google_product_category").text = str(cat)
            n += 1
    return n


def _price_band(it):
    p, s = _num(_text(it, "price")), _num(_text(it, "sale_price"))
    v = s if s is not None and p is not None and s < p else p
    if v is None:
        return None
    return "أقل من 100" if v < 100 else "100 إلى 299" if v < 300 else "300 إلى 599" if v < 600 else "600 فأكثر"


def _unit_measure(title):
    """يعيد (الكمية، الأساس) إن كان في العنوان وزن واحد لعبوة واحدة، وإلا None. والهدية التي بلا وزن لا تُحسب."""
    if not any(GIFT_RE.search(p) and WEIGHT_WORD.search(p) for p in title.split("+")):
        title = core_title(title)
    found = UNIT_RE.findall(title)
    if len(found) != 1 or COUNT_RE.search(title):
        return None
    v, unit = float(found[0][0].replace(",", ".")), found[0][1]
    grams = v * 1000 if unit in ("كيلوجرام", "كيلو", "كجم", "كغ") else v
    if grams <= 0:
        return None
    measure = (f"{grams / 1000:g}kg" if grams >= 1000 else f"{grams:g}g")
    return measure, ("1kg" if grams >= 1000 else "100g")


# تنقية وصف جوجل من النص غير المنتجي (البند M-13): الشحن والدفع والفروع والسجل التجاري
# ودعوات الشراء. جوجل يطلب وصف المنتج نفسه، والنص الترويجي يضعف المطابقة مع البحث.
# تُفصل الأقسام عند عناوينها المعروفة، ثم تُحذف كل جملة فيها علامة غير منتجية.
PROMO_HEADS = ["لسكان الرياض", "بقية المدن", "ما كيفية الحصول", "سااارع", "اضغط على زر", "أو اطلبه الآن",
               "من نحن", "خبرتنا", "سجل تجاري", "الرقم الضريبي", "فروعنا", "فروع مدينة", "فرع ",
               "لماذا تشتري منا", "تنبيه:", "التوصيل داخل", "التوصيل خارج", "الدفع الإلكتروني",
               "يحق لك الإرجاع", "نضمن", "تم فحص العسل", "توصيل مجان", "شحن مجان", "ضمان ذهبي"]
PROMO_RE = re.compile(r"لسكان الرياض|داخل الرياض|خارج الرياض|مدينة الرياض|بقية المدن|جميع المدن|شحن|توصيل|الاستلام|واتس|خدمة العملاء|للسلة|سااارع|نفاد الكمية|الكمية محدودة"
                      r"|من نحن|روضة الجبال|فروع|فرع |سجل تجاري|الرقم الضريبي|خبرتنا|الدفع|تابي|تمارا|مدى"
                      r"|Appl|الإرجاع|نضمن|تصفح|من هنـ|تنبيه|فوائده|تشتري منا|شهادة الفحص|كيفية الحصول")
YEARS_RE = re.compile(r"\b3[68](\s*)(عام|سنة)")   # تصحيح المالك 2026-09-24: عسل الجبال منذ 40 عامًا (وصف سلة يقول 36 أو 38)
# بلد المنشأ يبقى في العنوان والوصف كما هو (أمر المالك 2026-09-27)، فلا يُحذف هنا.


def owner_facts(it, store):
    """يصحّح سنوات خبرة عسل الجبال إلى 40 في كل المنصات. يعيد True إن تغيّر الوصف."""
    if store != "asal":
        return False
    d = it.find(G + "description")
    if d is None:
        d = it.find("description")
    if d is None or not d.text:
        return False
    t = YEARS_RE.sub(r"40\1\2", d.text)
    if t == d.text:
        return False
    d.text = t
    return True


def trim_promo(it):
    """يحذف من الوصف الجمل غير المنتجية. يعيد True إن تغيّر. لا يقصّر وصفًا إلى أقل من 40 حرفًا."""
    d = it.find(G + "description")
    if d is None:
        d = it.find("description")
    if d is None or not d.text:
        return False
    t = re.sub(r"<[^>]+>", " ", d.text).replace("&nbsp;", " ").replace("\xa0", " ")
    t = re.sub(r"\s+", " ", t).strip()
    for h in PROMO_HEADS:
        t = t.replace(h, "\n" + h)
    parts = [p.strip() for p in re.split(r"\n|(?<=[.!؟?])\s+", t)]
    kept = [p for p in parts if len(re.sub(r"\W", "", p)) >= 3 and not PROMO_RE.search(p)]
    new = " ".join(kept).strip()
    if len(new) < 40:
        new = t.replace("\n", " ")
    new = YEARS_RE.sub(r"40\1\2", new)
    d.text = new                                   # نص بلا وسوم HTML في كل الأحوال
    return new != t.replace("\n", " ")


def _load_skus(store):
    """معرّف المنتج ← رمز sku من صفحة المتجر (يكتبه dashboard\feed_reviews.py)."""
    try:
        return json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", store + "_skus.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def enrich_google(items, store):
    """يضيف الحقول الناقصة لكل منتج في ملف جوجل. يعيد عدّاد التغطية."""
    tiers = PERF_TIERS.get(store, {})
    n = {"category": 0, "label_0": 0, "label_1": 0, "label_2": 0, "label_3": 0, "unit_pricing": 0,
         "shipping_label": 0, "mpn": 0,
         "desc_trimmed": sum(trim_promo(it) for it in items)}

    def put(it, tag, value, key):
        if value and it.find(G + tag) is None and it.find(tag) is None:
            ET.SubElement(it, G + tag).text = str(value)
            n[key] += 1

    skus = _load_skus(store)
    for it in items:
        put(it, "mpn", skus.get(_text(it, "id")), "mpn")   # P-merchant-022: مفتاح مطابقة ملف التقييمات
        text = _text(it, "title") + " " + _text(it, "product_type")
        new = in_trial(store, _text(it, "id"))
        fam = family(it) if new else _family_of(text, FAMILIES) or ("أخرى", None)
        season = next((name for name, rx in SEASONS if rx.search(text)), "دائم")
        put(it, "google_product_category", fam[1], "category")
        put(it, "custom_label_0", "أداء " + tiers.get(_text(it, "id"), "د"), "label_0")
        put(it, "custom_label_1", season, "label_1")
        put(it, "custom_label_2", _price_band(it), "label_2")
        put(it, "custom_label_3", fam[0], "label_3")
        um = _unit_measure(_text(it, "title")) if new or not GIFT_RE.search(_text(it, "title")) else None
        if um and it.find(G + "unit_pricing_measure") is None:
            ET.SubElement(it, G + "unit_pricing_measure").text = um[0]
            ET.SubElement(it, G + "unit_pricing_base_measure").text = um[1]
            n["unit_pricing"] += 1
        # هيالة (M-01) وعريش (M-05): الشحن مدفوع إلا منتجات العروض المجانية الشحن؛ خدمة الشحن في Merchant
        # تقرأ هذا الوسم فتعلن لها شحنًا مجانيًّا.
        if store in FREE_SHIP_STORES and FREE_SHIP_STORES[store].search(_text(it, "title")):
            put(it, "shipping_label", "free", "shipping_label")
    n["merchant_image"] = merchant_image_overrides(items, store)
    return n


MERCHANT_IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "merchant_images.json")


def merchant_image_overrides(items, store):
    """صورة رديفة لـMerchant (جلسة الترجمة، أمر المالك 2026-09-27): تحل محل image_link في ملف جوجل
    فقط، وتنتقل صورة سلة الأصلية إلى أول additional_image_link. لا تمسّ صورة المتجر نفسه.
    الخريطة feeds_repo\\ci\\data\\merchant_images.json (M-32) بالشكل {"asal": {"<المعرّف>": "<رابط https>"}}."""
    try:
        with open(MERCHANT_IMAGES, encoding="utf-8") as fh:
            m = (json.load(fh) or {}).get(store) or {}
    except (OSError, ValueError):
        return 0
    done = 0
    for it in items:
        url = m.get(_text(it, "id"))
        img = it.find(G + "image_link")
        if not url or img is None or not str(url).startswith("https://") or img.text == url:
            continue
        old = img.text
        img.text = url
        extra = ET.Element(G + "additional_image_link")
        extra.text = old
        it.insert(list(it).index(img) + 1, extra)
        done += 1
    return done
