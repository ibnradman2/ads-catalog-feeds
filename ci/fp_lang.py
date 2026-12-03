# -*- coding: utf-8 -*-
"""حارس الترجمة وملف لغة ميتا (من catalog_feed_proxy)."""
import json, os, datetime as dt
import xml.etree.ElementTree as ET
from defusedxml.ElementTree import fromstring as safe_fromstring


def write_translation_guard(rows, BUILD):
    """حارس الترجمة (المادة 61 البند 9): نسبة المنتجات المكتملة الترجمة لكل متجر ولغة، ويكتب تغطيته
    (المجموع والمفحوص وما تعذّر) في BUILD/translation_guard.json ليقرأها حارس G-34 وشيخ الحراس."""
    # صف أوقفته ميزانية حاكم القراءة (Blocked، المادة 248 بند 4) يعني «غير معروف» لا «ناقص»: فيُحمل آخر فحص سليم لنفس
    # (المتجر × اللغة) إن كان عمره 6 ساعات فأقل، ويُسجَّل وقته الأصلي في checked_at وعلامة carried، فلا تنهار التغطية
    # بسبب تزاحم الميزانية على المصدر نفسه. وما قدم عن 6 ساعات يبقى غير مفحوص.
    now = dt.datetime.now()
    try:
        old = json.load(open(os.path.join(BUILD, "translation_guard.json"), encoding="utf-8"))
        old_rows = {(o.get("store"), o.get("lang")): dict(o, checked_at=o.get("checked_at") or old.get("as_of"))
                    for o in old.get("rows", [])}
    except (OSError, ValueError, AttributeError):
        old_rows = {}
    merged = []
    for r in rows:
        if r.get("stopped"):
            o = old_rows.get((r.get("store"), r.get("lang")))
            try:
                age_h = (now - dt.datetime.fromisoformat(o["checked_at"])).total_seconds() / 3600 if o and o.get("checked_at") else None
            except (ValueError, TypeError):
                age_h = None
            if o and not o.get("stopped") and age_h is not None and age_h <= 6 and o.get("total"):
                r = dict(o, carried=True, stopped=None, blocked_now=r["stopped"])
        else:
            r = dict(r, checked_at=now.isoformat(timespec="seconds"))
        merged.append(r)
    rows = merged
    total = sum(r["total"] for r in rows)
    done = sum(r["translated"] for r in rows)
    # التغطية (المادة 146 البند 2) = ما فحصه الحارس من أزواج (متجر × لغة × منتج): كل زوج يُعدّ ويُقارن بالمصدر العربي،
    # فمنتج بلا ترجمة مفحوص وناقصه مسجّل. وما تعذّر فحصه (توقف جلب صفحات اللغة) وحده يدخل «غير المفحوص».
    # اكتمال الترجمة نفسه مقياس منفصل (translated/translated_pct) يحكم عليه حارس G-34.
    # توقف الجلب (Blocked أو 429) يمنع تحديث الصفحات لا فحصها: المنتج ذو الصفحة المحفوظة يُقارن بالمصدر العربي من
    # الكاش فهو مفحوص، وغير المفحوص منتج بلا صفحة محفوظة (no_page). والصف القديم بلا الحقل يُعدّ كله غير مفحوص.
    unchecked = sum(min(r["total"], r.get("no_page", r["total"])) for r in rows if r.get("stopped"))
    checked = total - unchecked
    out = {"as_of": dt.datetime.now().isoformat(timespec="seconds"),
           "coverage": {"total": total, "checked": checked, "unchecked": unchecked,
                        "pct": round(checked / total * 100, 1) if total else 100.0,
                        "translated": done, "translated_pct": round(done / total * 100, 1) if total else 100.0},
           "rows": [dict(r, pct=round(r["translated"] / r["total"] * 100, 1) if r["total"] else 100.0) for r in rows],
           "carried": sum(1 for r in rows if r.get("carried")),
           "stopped": sorted({r["stopped"] for r in rows if r.get("stopped")})}
    json.dump(out, open(os.path.join(BUILD, "translation_guard.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _meta_language_override(xml_bytes, lang):
    """يحوّل ملف ميتا الكامل إلى ملف لغة: g:id وg:override وtitle وdescription وlink وmobile_link فقط."""
    G = "{http://base.google.com/ns/1.0}"
    root = safe_fromstring(xml_bytes)
    keep = {G + "id", G + "title", G + "description", G + "link", G + "mobile_link",
            "title", "description", "link", "mobile_link"}
    for it in root.iter("item"):
        for ch in list(it):
            if ch.tag not in keep:
                it.remove(ch)
        ET.SubElement(it, G + "override").text = lang
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
