# -*- coding: utf-8 -*-
"""تنظيف نص ملفات اللغات: العنوان بلا عبارات ترويجية، والوصف بلا ترويج ولا ادّعاء صحي (فُصلت من feed_english.py، 2026-12-25)."""
import html
import re

AR = re.compile(r"[\u0600-\u06FF]")
# جمل غير منتجية في الوصف الإنجليزي، مقابل PROMO_RE العربي (البند M-13): الشحن والدفع والفروع
# والسجل التجاري ودعوات الشراء واسم الشركة والتنبيه. وجمل الادّعاء الصحي (البند P-asal-merchant-003).
EN_PROMO_RE = re.compile(
    r"riyadh|cities|shipping|delivery|deliver|receipt|whatsapp|customer service|cash|payment|pay |"
    r"tabby|tamara|mada|apple pay|installment|credit card|branch|commercial registration|tax number|"
    r"who are we|about us|rawdat|our experience|years in the honey|return within|right to return|"
    r"guarantee|hurry|stock runs out|quantity is limited|add to cart|click|order it now|order now|"
    r"examination certificate|examined in the laboratory|alert|food and drug|medical benefits|"
    r"research its benefits|why buy|mall|street|location link", re.I)
EN_CLAIM_RE = re.compile(
    r"\btreat|\bcure|heal|disease|immun|doctor|medic|inflamm|\bpain|diabet|cough|throat|wound|burn|"
    r"infection|bacteri|virus|antibiot|blood pressure|liver|stomach|colon|joint|anemia|nerve|insomnia|"
    r"strengthen|boost|prevent|symptom|patient|therap|health", re.I)
YEARS_RE = re.compile(r"\b3[68](\s*)years", re.I)   # عسل الجبال منذ 40 عامًا (أمر المالك 2026-09-24)
PAREN_AR = re.compile(r"\s*[(（][^()（）]*[\u0600-\u06FF][^()（）]*[)）]")


def drop_arabic(desc, title):
    """كلمة عربية بين قوسين في وصف إنجليزي سليم تُحذف بقوسيها، والجملة التي يبقى فيها عربي تُحذف. كانت كلمة واحدة
    «nakhwa (نخوة)» تُخرج المنتج كله من ملفات الإنجليزية الثلاثة بحارس النقاء (هيالة 257201169، 2026-12-22)."""
    t = PAREN_AR.sub("", desc)
    t = " ".join(p for p in re.split(r"(?<=[.!?])\s+", t) if not AR.search(p)).strip()
    return t if len(t) >= 40 else title


# الاسم الإنجليزي الشائع لعشبة العنز فيه كلمة يقرؤها جوجل محتوى جنسيًّا، فقيّد منتجات الخلطة في إعلانات العرض
# (sexual_interests وrestricted_nfs، P-1760، 2026-12-17). والبديل اسمها العلمي Epimedium، وهو العشبة نفسها.
GOAT_WEED_RE = re.compile(r"horny[\s-]+goat[\s-]+weed(?:\s*[(（]\s*epimedium\s*[)）])?", re.I)


def clean_desc(body_html, title):
    """نص الوصف الإنجليزي بلا HTML، بلا جمل ترويجية أو ادّعاءات صحية، و40 عامًا بدل 36 أو 38."""
    t = re.sub(r"</(p|li|h\d|div)>|<br\s*/?>", "\n", body_html or "", flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ")
    parts = [re.sub(r"\s+", " ", p).strip(" -•") for p in re.split(r"\n|(?<=[.!?])\s+", t)]
    kept = [p for p in parts if len(re.sub(r"\W", "", p)) >= 3
            and not EN_PROMO_RE.search(p) and not EN_CLAIM_RE.search(p)]
    new = YEARS_RE.sub(r"40\1years", " ".join(kept)).strip()
    new = GOAT_WEED_RE.sub("Epimedium", new)
    return new if len(new) >= 40 else title


# عبارات ترويجية في العنوان يرفضها جوجل بالرمز non_product_data (37 منتجًا في أول سحب 2026-09-27):
# الشحن المجاني ونسبة الخصم والدفع عند الاستلام وبادئة «عرض/عروض ...:».
TITLE_PROMO = [re.compile(p, re.I) for p in (
    r"\(\s*free\s+shipping\s*\)", r"\bwith\s+free\s+shipping\b", r"\bfree\s+shipping\b",
    r"\b(?:at|with)\s+an?\s+\d+(?:\.\d+)?\s*%\s*discount\b", r"\b\d+(?:\.\d+)?\s*%\s*(?:discount|off)\b",
    r"\b(?:and\s+)?pay(?:ment)?\s+(?:on|upon)\s+(?:delivery|receipt)\b", r"\bcash\s+on\s+delivery\b",
    r"^[^:]{0,40}\boffers?\s*:\s*", r"\s+offers?\b(?=\s*,)", r"^(?:an?\s+)?offer\s+(?:of\s+)?")]
# العبارات نفسها في باقي لغات الملفات (المفتاح رمز سلة في الرابط). كان التنظيف للإنجليزية وحدها،
# فبقي «توصيل مجاني» ونسبة الخصم في 39 عنوانًا هنديًّا (2026-11-29) وفي عناوين اللغات الأخرى.
# في كل لغة: الشحن المجاني، ونسبة الخصم، والتقسيط والدفع عند الاستلام، وبادئة «عرض:» بكلمتين قبلها أو أقل
# (البادئة الأطول تبقى لأنها اسم المنتج نفسه)، ومعها حرف العطف الذي قبلها.
_NUKTA_F = "(?:फ़?|फ़)"          # «फ़» مركّبة أو مفصولة
_OFFER_HEAD = r"^(?:[^\s:：]+\s+){0,2}"
TITLE_PROMO_L = {lang: [re.compile(p, re.I) for p in pats] for lang, pats in {
    "hi": (r"(?:(?:और|तथा)\s+)?(?:मु" + _NUKTA_F + r"्त|" + _NUKTA_F + r"्री|निःशुल्क)\s+(?:होम\s+)?(?:डिलीवरी|डिलिवरी|शिपिंग)(?:\s+के\s+साथ)?",
           r"(?:(?:और|तथा)\s+)?(?:\d+(?:\.\d+)?\s*%\s*(?:की\s+)?छूट(?:\s+(?:पर|के\s+साथ))?|छूट\s+(?:पर|के\s+साथ))",
           r"(?:(?:और|तथा)\s+)?(?:(?:क़?|क़)िस्तों\s+में\s+भुगतान(?:\s+की\s+सुविधा)?|(?:डिलीवरी|प्राप्ति)\s+पर\s+भुगतान|कैश\s+ऑन\s+डिलीवरी)",
           _OFFER_HEAD + r"ऑ" + _NUKTA_F + r"(?:र|र्स)\s*:\s*"),
    # «na may» (مع) تُحذف مع الشحن والخصم، وإلا انتهى العنوان بـ«na may» (2026-12-02).
    # والخصم بالكلمة أيضًا: «36 Porsiyentong Diskwento» و«Diskwentong 15 Porsyento».
    "tl": (r"(?:\b(?:at|na\s+may|may)\s+)?\bLibreng\s+(?:Pagpapadala|Padala|Delivery|Shipping|Paghahatid)\b",
           r"(?:\b(?:na\s+)?may\s+)?(?:\b\d+(?:\.\d+)?\s*(?:%|Porsi?yento(?:ng)?)\s*(?:na\s+)?(?:Diskwento|Bawas|Off)\b"
           r"|\bDiskwentong\s+\d+(?:\.\d+)?\s*(?:%|Porsi?yento)\b)",
           r"(?:\bat\s+)?\b(?:Hulugan|Bayad\s+sa\s+Pagdating)\b",
           _OFFER_HEAD + r"Alok\s*:\s*"),
    "ind": (r"(?:\b(?:dengan|dan)\s+)?\b(?:Gratis\s+(?:Ongkir|Ongkos\s+Kirim|Pengiriman)|(?:Pengiriman|Ongkos\s+Kirim)\s+Gratis|Free\s+Ongkir)\b",
            r"(?:\bdengan\s+)?(?:\b(?:Diskon|Potongan)\s+\d+(?:[.,]\d+)?\s*%|\b\d+(?:[.,]\d+)?\s*%\s*(?:Diskon|Off)\b)",
            r"(?:\b(?:dan|dengan)\s+)?\b(?:Bisa\s+)?(?:Cicilan|Cicil|Bayar\s+di\s+Tempat)\b",
            _OFFER_HEAD + r"(?:Penawaran|Promo)\s*:\s*"),
    "fr": (r"(?:\b(?:et|avec)\s+)?\blivraison\s+(?:gratuite|offerte)\b",
           r"(?:\bavec\s+)?\b(?:\d+(?:[.,]\d+)?\s*(?:%|pour\s+cent)\s*de\s+(?:remise|réduction)|(?:remise|réduction)\s+de\s+\d+(?:[.,]\d+)?\s*(?:%|pour\s+cent))",
           r"(?:\bet\s+)?\bpaiement\s+(?:échelonné|en\s+plusieurs\s+fois|à\s+la\s+livraison)",
           _OFFER_HEAD + r"Offres?\s*:\s*"),
    "tr": (r"(?:\bve\s+)?\b(?:Ücretsiz|Bedava)\s+(?:Kargo|Teslimat)\w*",
           r"(?:%\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*%|\d+\s+yüzde)\s*[İIi]ndirim\w*",
           r"(?:\bve\s+)?\b(?:Taksit\s+[İIi]mk[aâ]n[ıi]|Taksitli\s+[Öö]deme|Kapıda\s+[Öö]deme)",
           _OFFER_HEAD + r"(?:Kampanya|Fırsat|Teklif)\s*:\s*"),
    "zh": (r"免费(?:配送|送货|运送|快递|邮寄)|包邮|免运费",
           r"立减\s*(?:\d+(?:\.\d+)?\s*%|百分之[零一二三四五六七八九十百]+)|\d+(?:\.\d+)?\s*%\s*(?:折扣|优惠)",
           r"分期付款|货到付款",
           r"^[^:：\s]{0,8}(?:优惠|特惠|特价)\s*[:：]\s*"),
    "es": (r"(?:\b(?:y|con)\s+)?\benv[íi]o\s+(?:gratis|gratuito)\b",
           r"(?:\bcon\s+(?:un\s+)?)?(?:\b\d+(?:[.,]\d+)?\s*%\s*(?:de\s+)?descuento|\bdescuento\s+del?\s+\d+(?:[.,]\d+)?\s*%)",
           r"(?:\bcon\s+)?(?:\b(?:\d+(?:[.,]\d+)?|[a-záéíóú]+(?:\s+y\s+[a-záéíóú]+)?)\s+por\s+ciento\s+de\s+descuento|\bdescuento\s+del?\s+(?:\d+(?:[.,]\d+)?|[a-záéíóú]+(?:\s+y\s+[a-záéíóú]+)?)\s+por\s+ciento)",
           r"(?:\by\s+)?\bpago\s+(?:a\s+plazos|en\s+cuotas|contra\s+entrega|al\s+recibir)\b",
           _OFFER_HEAD + r"Ofertas?\s*:\s*"),
    "ur": (r"(?:اور\s+)?مفت\s+(?:ہوم\s+)?(?:ڈیلیوری|ڈلیوری|شپنگ|ترسیل)(?:\s+کے\s+ساتھ)?",
           r"(?:اور\s+)?[\d۰-۹]+(?:\.\d+)?\s*(?:%|فیصد)\s*(?:کی\s+)?(?:رعایت|ڈسکاؤنٹ|چھوٹ)(?:\s+(?:پر|کے\s+ساتھ))?",
           r"(?:اور\s+)?(?:اقساط|قسطوں)\s*(?:میں\s+ادائیگی\s*)?(?:کی\s+سہولت)?",
           _OFFER_HEAD + r"آفر\s*:\s*"),
}.items()}
TITLE_PROMO_L["id"] = TITLE_PROMO_L["ind"]      # رمز Merchant للإندونيسية


def clean_title(title, lang="en"):
    """العنوان بلا عبارات ترويجية في كل اللغات؛ يعود العنوان كما هو إن صار أقصر من 10 أحرف (4 في الصينية).
    الإنجليزية بسلوكها الأصلي حرفًا بحرف، وباقي اللغات بعباراتها في TITLE_PROMO_L فوق الإنجليزية."""
    t = title
    for rx in TITLE_PROMO + (TITLE_PROMO_L.get(lang, []) if lang != "en" else []):
        t = rx.sub(" ", t)
    if lang == "en":
        t = re.sub(r"\(\s*\)", " ", t)
        t = re.sub(r"\s*\+\s*(?=\+|$)", " ", t)
        t = re.sub(r"\s+([,)])", r"\1", re.sub(r"\s+", " ", t)).strip(" ,-+:")
        return t[:1].upper() + t[1:] if len(t) >= 10 else title
    if t == title:
        return title
    t = re.sub(r"[(（]\s*[)）]|\s*[(（]\s*$", " ", t)                 # قوس فارغ، أو قوس مفتوح في آخر العنوان
    t = re.sub(r"[,،，、]\s*(?=[,،，、+]|[(（]|$)", " ", t)            # فاصلة بقيت بلا ما بعدها
    for _ in range(3):
        t = re.sub(r"\s*\+\s*(?=\+|[,،，、]|[(（]|$)", " ", t)       # «+» بقيت بلا ما بعدها
    t = re.sub(r"\s+([,،，、)）])", r"\1", re.sub(r"\s+", " ", t)).strip(" ,-+:،，、：")
    if len(t) < (4 if lang == "zh" else 10):       # العنوان الصيني قصير بطبعه
        return title
    return ("İ" + t[1:] if lang == "tr" and t[:1] == "i" else t[:1].upper() + t[1:])
