# -*- coding: utf-8 -*-
"""تنظيف ملفات المنتجات: الوصف الطويل، وسعر الخصم غير الصالح، والادّعاءات الصحية (من catalog_feed_proxy)."""
import json, os, re

# ملفات تُنظَّف قبل النشر: الوصف فوق 5000 حرف يرفضه سناب، وسعر الخصم غير الأقل خصم وهمي
# (البند P-asal-snap-003). يضيف كل متجر نفسه من جلسته بعد اعتماد المالك.
CLEAN = {("asal", "snap"), ("asal", "google")}
DESC_MAX = 4900
G = "{http://base.google.com/ns/1.0}"


def _num(text):
    m = re.search(r"\d+(?:\.\d+)?", (text or "").replace(",", ""))
    return float(m.group()) if m else None


def _drop_bad_sale(it):
    """يحذف سعر التخفيض إن لم يكن أقل من السعر، لأن جوجل يرفضه (D-176، ثم M-43 لكل المتاجر)."""
    dropped = False
    for tag in (G + "sale_price", "sale_price"):
        sp = it.find(tag)
        if sp is None:
            continue
        pr = it.find(G + "price")
        if pr is None:
            pr = it.find("price")
        s, p = _num(sp.text), _num(pr.text if pr is not None else None)
        if s is not None and p is not None and s >= p:
            it.remove(sp)
            for extra in (G + "sale_price_effective_date", "sale_price_effective_date"):
                e = it.find(extra)
                if e is not None:
                    it.remove(e)
            dropped = True
    return dropped


def clean_item(it):
    """ينظّف الوصف ويحذف سعر الخصم غير الصالح. يعيد (وصف قُصّ؟، خصم حُذف؟)."""
    cut = dropped = False
    d = it.find(G + "description")
    if d is None:
        d = it.find("description")
    if d is not None and d.text:
        t = re.sub(r"<[^>]+>", " ", d.text).replace("&nbsp;", " ").replace("\xa0", " ")
        t = re.sub(r"[ \t]+", " ", t)
        t = re.sub(r"\s*\n\s*", "\n", t).strip()
        if len(t) > DESC_MAX:
            head = t[:DESC_MAX]
            end = max(head.rfind(c) for c in (".", "!", "؟", "\n"))
            t = head[:end + 1] if end > DESC_MAX // 2 else head[:head.rfind(" ")]
            cut = True
        d.text = t.strip()
    dropped = _drop_bad_sale(it) or dropped
    return cut, dropped


# منتجات رفضتها ميتا لادّعاءات علاجية في الوصف (البند P-asal-meta-004).
# تُحذف من وصفها الجمل التي فيها ادّعاء صحي، في ملف ميتا فقط، والمتجر بلا تغيير.
CLAIMS_IDS = {("asal", "meta"): {"1086532456", "1204991584", "1228632179", "1281597213",
                                 "1293030213", "1994787951", "453091196", "622456174",
                                 # عبوات طلح كبيرة غير مرفوضة، بالوصف نفسه (البند P-asal-meta-006)
                                 "1262276205", "797605987", "1571578210", "63390305"}}
# رفضها جوجل للسبب نفسه (personal_hardships)، فيأخذ ملف جوجل الوصف البديل ذاته (البند P-asal-merchant-003).
CLAIMS_IDS[("asal", "google")] = CLAIMS_IDS[("asal", "meta")]
CLAIM_RE = re.compile(r"علاج|دواء|دكتور|طبيب|صيدلي|شفاء|يشفي|مرض|التهاب|ألم(?!اني)|آلام|مناعة|سكري|سكرية"
                      r"|ضغط الدم|الكبد|المعدة|القولون|الباطنية|جرثوم|بكتير|فيروس|مضاد|مفاصل"
                      r"|يقوي|تقوية|يعالج|الكحة|الحلق|الجروح|الحروق|الوقاية"
                      r"|فقر الدم|الأنيميا|الدوخة|الأعصاب|الشيخوخة|آثار جانبية|نتائج فعالة|يعانون|يعاني|صحة|صحي|جروح|كحة|صدره|والصدر|أعصاب|الأرق|مهدئ|مرمم|يريحهم|يريحه")


# وصف بديل مكتوب لكل منتج من المنتجات أعلاه (البند P-asal-meta-005).
_OVR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "meta_desc_override.json")
DESC_OVERRIDE = json.load(open(_OVR, encoding="utf-8")).get("asal", {}) if os.path.exists(_OVR) else {}


def strip_claims(it):
    """يحذف من الوصف كل جملة فيها ادّعاء صحي. يعيد عدد الجمل المحذوفة."""
    d = it.find(G + "description")
    if d is None:
        d = it.find("description")
    if d is None or not d.text:
        return 0
    t = re.sub(r"<[^>]+>", " ", d.text).replace("&nbsp;", " ").replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    parts = re.split(r"(?<=[.!؟:\n·])", t)
    kept = [x for x in parts if not CLAIM_RE.search(x)]
    d.text = re.sub(r"\s*\n\s*", "\n", "".join(kept)).strip()
    return len(parts) - len(kept)


# كلمة المالك 2026-12-27 (المادة 59): بلد السدر الطبيعي بخط صغير في صفحة المنتج وحدها، ولا يُذكر في إعلان.
# فيُحذف سطر «بلد المنشأ» الذي فيه الصين من وصف المنتج في كل ملفات الإعلانات، والمتجر بلا تغيير.
_GAP = r"(?:\s|&nbsp;|<[^>]+>)*"
ORIGIN_CN = re.compile(r"بلد\s+المنشأ" + _GAP + ":?" + _GAP + r"(?:(?:السدر(?:\s+الطبيعي)?|العسل)\s*:\s*)?الصين(?![ء-ي])"
                       r"(?:\s*،\s*و[^:،<\n]{2,25}:\s*(?:مصر|تركيا|ألمانيا|باكستان|جبال\s+الهمالايا))*")


def drop_origin(it):
    """يحذف سطر المنشأ من الوصف. يعيد صحيحًا إن حذف."""
    hit = False
    for tag in (G + "description", "description"):
        d = it.find(tag)
        if d is not None and d.text and ORIGIN_CN.search(d.text):
            d.text, hit = ORIGIN_CN.sub(" ", d.text), True
    return hit
