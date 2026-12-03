# -*- coding: utf-8 -*-
"""الصور الإضافية في ملفي سناب وجوجل (من catalog_feed_proxy)."""
import json, os
import xml.etree.ElementTree as ET
from fp_clean import G
from fp_enrich import _text

EXTRA_IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "extra_images.json")
# معرض صور كل منتج من صفحته في المتجر (يكتبه dashboardeed_reviews.py يوميًّا، خطة Merchant 2026-10-19).
STORE_IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "store_images.json")
MAX_EXTRA_IMAGES = 10            # حد جوجل لـadditional_image_link


def _img_key(url):
    """مفتاح الصورة في سلة: آخر جزء من اسم الملف، فنسخة 1000x1000 والأصل صورة واحدة."""
    return (url or "").strip().split("?")[0].rsplit("/", 1)[-1].rsplit("-", 1)[-1]


def _json_store(path, store, sub=None):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh) or {}
    except (OSError, ValueError):
        return {}
    return ((d.get(sub) or {}) if sub else d).get(store) or {}


def extra_image_links(items, store):
    r"""صور إضافية في ملفي سناب وجوجل، بلا تغيير الصورة الرئيسية ولا تكرار صورة، حتى 10 في المنتج:
    1) ci\data\extra_images.json لمنتجات بعينها (أمر المالك 2026-10-06، عسل الجبال 6) بعد image_link مباشرة،
    2) ثم صور المعرض الجديدة فعلًا ci\data\store_images.json (خطة Merchant 2026-10-19) بعد آخر صورة إضافية.
    يعيد عدد الصور المضافة."""
    pinned = _json_store(EXTRA_IMAGES, store)
    shelf = _json_store(STORE_IMAGES, store, "stores")
    done = 0
    for it in items:
        pid = _text(it, "id")
        img = it.find(G + "image_link")
        if img is None:
            continue
        have = {_img_key(img.text)} | {_img_key(e.text) for e in it.findall(G + "additional_image_link")}
        # store_images.json فيه الجديد فعلًا وحده: يصفّيه feed_reviews بالمفتاح والبصمة من نسخ ملف سلة
        for group, front in ((pinned.get(pid) or [], True), (shelf.get(pid) or [], False)):
            cur = it.findall(G + "additional_image_link")
            pos = list(it).index(img) + 1 if front or not cur else list(it).index(cur[-1]) + 1
            for u in group:
                if len(it.findall(G + "additional_image_link")) >= MAX_EXTRA_IMAGES:
                    break
                if str(u).startswith("https://") and _img_key(u) not in have:
                    e = ET.Element(G + "additional_image_link")
                    e.text = u
                    it.insert(pos, e)
                    have.add(_img_key(u))
                    pos += 1
                    done += 1
    return done
