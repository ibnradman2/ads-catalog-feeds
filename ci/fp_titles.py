# -*- coding: utf-8 -*-
"""عناوين ملف جوجل المحسّنة والملف التكميلي (من catalog_feed_proxy)."""
import json
import os
import re
import xml.etree.ElementTree as ET
from defusedxml.ElementTree import fromstring as safe_fromstring
from fp_clean import G
from fp_enrich import FAMILIES, PERF_TIERS, _text


# تحسين عناوين ملف جوجل العربي (خطة Merchant 2026-10-19، أمر المالك بالتنفيذ في كل المتاجر).
# جوجل يطابق البحث بكلمات العنوان أولًا، وعناويننا قصيرة (28 إلى 43 حرفًا من 150 متاحة) وبعضها فيه نص ترويجي
# يخالف إرشاداته. التحسين: توحيد الوحدات، وحذف «شحن مجاني» والخصم من العنوان، و«طبيعي» للعسل الصافي
# (المادة 59: وصف صحيح لا ادعاء)، واسم العلامة في آخره. ويُستثنى منه المنتج في شريحة «أ» (نصف النقرات الأول):
# حماية للكسبان (المادتان 271 و277) ومجموعة مقارنة تقيس الأثر بعد 14 يومًا.
# يُطبَّق على الملف المنشور وحده، وملفات اللغات تُبنى من العنوان الأصلي كما كانت.
TITLE_UNITS = [(re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:جم|غم|غرام|جرام|gm|g)(?![A-Za-zء-ي])"), r"\1 جرام"),
               (re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:كيلوجرام|كيلو جرام|كيلو غرام|كجم|كغ|كيلو|kg)(?![A-Za-zء-ي])"), r"\1 كيلو")]
TITLE_PROMO = re.compile(r"\s*[+،,-]?\s*\(?\s*(?:مع\s+|و)?شحن مجاني\s*\)?|\s*\(?\s*(?:بخصم|خصم)\s*\d+(?:[.,]\d+)?\s*[%٪]\s*\)?")
PURE_HONEY = {"سدر", "طلح", "سمرة", "زهور", "مجرى أبيض", "مانوكا", "عسل آخر"}
NOT_PURE = re.compile(r"مكسرات|زنجبيل|ليمون|كركم|نكهة|خلطة|مشروب")   # عسل مخلوط بغيره: لا «طبيعي»
BRAND_SHORT = {"مؤسسة خيرات عريش للتجارة": "عريش", "إنصاف العسل": "إنصاف"}
TITLE_MAX = 150


def better_title(title, brand, family):
    """يعيد العنوان المحسّن، أو العنوان نفسه إن لم يلزم تغيير."""
    t = TITLE_PROMO.sub("", title)
    for rx, rep in TITLE_UNITS:
        t = rx.sub(rep, t)
    t = re.sub(r"\s+", " ", t).strip(" -+،,")
    if family in PURE_HONEY and "عسل" in t and "طبيعي" not in t and "+" not in t and not NOT_PURE.search(t):
        m = re.match(r"^(.*?عسل[^\d+]*?)\s+(\d.*)$", t)
        t = f"{m.group(1)} طبيعي {m.group(2)}" if m else t + " طبيعي"
    b = BRAND_SHORT.get(brand, brand)
    if b and b not in t and len(t) + len(b) + 3 <= TITLE_MAX:
        t = f"{t} - {b}"
    return t[:TITLE_MAX].strip()


# تصحيح العنوان العربي لمنتج رفضه جوجل بسياسة خاطئة (P-3985، 2027-01-02): الملف نفسه الذي تقرؤه اللغات
# (feed_english.TITLE_FIX)، بالمفتاح "<متجر>:ar:<المعرّف>". والمفتاح "<متجر>:ar:<المعرّف>:desc" قائمة [قديم، جديد]
# تستبدل عبارة في الوصف المنشور. يغلب استثناء شريحة «أ»، لأن المرفوض لا يُعرض أصلًا.
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "title_fix.json"), encoding="utf-8") as _f:
        AR_FIX = {k: v for k, v in json.load(_f).items() if ":ar:" in k}
except (OSError, ValueError):
    AR_FIX = {}


def fix_rejected(it, store):
    """يطبّق تصحيح المنتج المرفوض على عنصره. يعيد صحيحًا إن تغيّر شيء."""
    key, changed = f"{store}:ar:{_text(it, 'id')}", False
    el, title = it.find(G + "title"), AR_FIX.get(key)
    if el is not None and title and el.text != title:
        el.text, changed = title, True
    de, pair = it.find(G + "description"), AR_FIX.get(key + ":desc")
    if de is not None and pair and pair[0] in (de.text or ""):
        de.text, changed = de.text.replace(pair[0], pair[1]), True
    return changed


def improve_titles(xml_bytes, store):
    """يحسّن عناوين ملف جوجل العربي خارج شريحة «أ». يعيد (xml، عدد المتغيّر، عيّنات قبل/بعد)."""
    root = safe_fromstring(xml_bytes)
    tiers = PERF_TIERS.get(store, {})
    n, samples = 0, []
    for it in root.findall(".//item"):
        el = it.find(G + "title")
        if f"{store}:ar:{_text(it, 'id')}" in AR_FIX:
            n += fix_rejected(it, store)
            continue
        if el is None or not (el.text or "").strip() or tiers.get(_text(it, "id")) == "أ":
            continue
        old = el.text.strip()
        text = old + " " + _text(it, "product_type")
        fam = next((name for name, _, rx in FAMILIES if rx.search(text)), "أخرى")
        new = better_title(old, _text(it, "brand").strip(), fam)
        if new != old:
            el.text = new
            n += 1
            if len(samples) < 8:
                samples.append((old, new))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), n, samples


# متجر يجلب Merchant ملفه العربي من سلة مباشرة لا من ملفنا (إنصاف، insaf_mc_fetch.py): تصله العناوين المحسّنة
# والصور الإضافية بمصدر تكميلي في Merchant يقرأ هذا الملف (خطة Merchant 2026-10-19). اسمه بلاحقة -sup
# فيُعامل في شرط النشر معاملة ملفات اللغات: نقصه تحذير لا يوقف النشر.
SUPPLEMENT_STORES = {"insaf"}


# ملف سلة الخام لا يحمل هذه الحقول، وجوجل يقرؤه مباشرة في إنصاف: كانت 0 من 38 منتجًا عربيًّا (2026-12-22).
SUP_FIELDS = ("google_product_category", "mpn", "unit_pricing_measure", "unit_pricing_base_measure",
              "custom_label_0", "custom_label_1", "custom_label_2", "custom_label_3")


def supplement_xml(pub_xml, base_xml, tech=None):
    """ملف تكميلي: المعرّف والعنوان وكل الصور الإضافية، لكل منتج تغيّر عنوانه أو له صور إضافية.
    tech(pid) = هل يأخذ المنتج الحقول الفنية SUP_FIELDS أيضًا."""
    base = {_text(it, "id"): _text(it, "title") for it in safe_fromstring(base_xml).findall(".//item")}
    rss = ET.Element("rss", {"version": "2.0"})
    ch = ET.SubElement(rss, "channel")
    ET.SubElement(ch, "title").text = "supplemental: titles and images"
    n = 0
    for it in safe_fromstring(pub_xml).findall(".//item"):
        pid, title = _text(it, "id"), _text(it, "title")
        imgs = [e.text for e in it.findall(G + "additional_image_link") if (e.text or "").startswith("https://")]
        extra = [(t, _text(it, t)) for t in SUP_FIELDS if _text(it, t)] if tech and tech(pid) else []
        if not pid or (title == base.get(pid) and not imgs and not extra):
            continue
        row = ET.SubElement(ch, "item")
        ET.SubElement(row, G + "id").text = pid
        if title != base.get(pid) or imgs:      # من دخل للحقول الفنية وحدها يبقى عنوانه من سلة مباشرة
            ET.SubElement(row, G + "title").text = title
        for u in imgs:
            ET.SubElement(row, G + "additional_image_link").text = u
        for t, v in extra:
            ET.SubElement(row, G + t).text = v
        n += 1
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True), n
