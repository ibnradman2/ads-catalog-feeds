# -*- coding: utf-8 -*-
r"""يبني ملف منتجات وسيطًا يحمل معاملات التتبع لكل منتج — المتاجر الثلاثة.

لماذا: سناب لا يقبل معاملات الرابط لإعلانات الكتالوج إلا داخل حقل link لكل منتج في ملف
المنتجات نفسه قبل رفعه (لا حقل «معاملات» على الحملة ولا المجموعة ولا التصميم). وسلة لا تتيح
إضافة هذه المعاملات في مولّد الملف. فالحل: نقرأ ملف سلة كما هو، ونضيف المعاملات إلى رابط كل
منتج، ونكتب ملفًّا جديدًا تُوجَّه إليه المنصة بدل ملف سلة.

المعاملات بالمعرّفات فقط (لا أسماء). ماكروهات سناب المقبولة داخل حقل الرابط:
  {{campaign.id}} · {{adSet.id}} · {{ad.id}} · {{campaign.name}} · {{adSet.name}}
وميتا يستعمل {{campaign.id}} و{{adset.id}} و{{ad.id}} بالصيغة نفسها.

  python dashboard\catalog_feed_proxy.py            # يبني الملفات ويتحقّق منها
  python dashboard\catalog_feed_proxy.py --check    # فحص فقط بلا كتابة
"""
import json, sys, os, re, datetime as dt
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import xml.etree.ElementTree as ET
from defusedxml.ElementTree import fromstring as safe_fromstring  # ملف خارجي: تحصين ضد XXE
import requests
import feed_english

# مجلد النواتج. على GitHub Actions يُمرَّر مجلد مؤقت عبر FEEDS_BUILD_DIR؛ ومحليًّا يبقى كما كان.
BUILD = os.environ.get("FEEDS_BUILD_DIR") or r"C:\ads-api\dashboard\build"
OUT = os.path.join(BUILD, "feeds")
# على GitHub Actions تُقرأ مصادر سلة من السرّ CATALOG_FEEDS_JSON (محتوى catalog_feeds.json كاملًا).
IN_CI = os.environ.get("GITHUB_ACTIONS") == "true"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# معاملات التتبع لكل منصة (بالمعرّفات فقط)
PARAMS = {
    "snap": "utm_source=snapchat&utm_medium=paid&utm_campaign={{campaign.id}}&utm_content={{adSet.id}}&utm_term={{ad.id}}",
    "meta": "utm_source={{site_source_name}}&utm_medium=paid&utm_campaign={{campaign.id}}&utm_content={{adset.id}}&utm_term={{ad.id}}",
    # جوجل: رابط نظيف بلا utm (M-23، P-merchant-017). لاحقة الرابط على مستوى الحساب في جوجل Ads تضيف
    # utm بمعرّفات الحملة والمجموعة للنقرة المدفوعة (dashboard/utm_google.py). والقوائم المجانية تبقى
    # بلا وسم مدفوع، فيسمها Merchant بـsrsltid. وكان {campaignid} يبقى في الرابط حرفيًّا.
    "google": "",
}
# مصادر ملفات سلة (تُقرأ من ملف الأسرار حتى لا يظهر المقطع السرّي في الكود)
SOURCES = os.path.join(BUILD, "catalog_feeds.json")

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NS = {"g": "http://base.google.com/ns/1.0"}
ET.register_namespace("g", NS["g"])


def add_params(url, suffix):
    """يضيف المعاملات إلى الرابط بعد حذف أي utm قديم، ويبقي بقية المعاملات."""
    if not url:
        return url
    p = urlsplit(url)
    keep = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    query = "&".join(x for x in (urlencode(keep), suffix) if x)
    return urlunsplit((p.scheme, p.netloc, p.path, query, p.fragment))


def load_sources():
    r"""روابط ملفات سلة الحقيقية. تُقرأ من build\catalog_feeds.json إن وُجد، وإلا تُجلب من سناب.

    تقارير التدقيق تُقنّع المقطع السرّي في الرابط، فلا تصلح مصدرًا هنا.
    الأولوية: متغيّر البيئة CATALOG_FEEDS_JSON ثم الملف المحلي ثم سناب (محليًّا فقط).
    """
    env_json = os.environ.get("CATALOG_FEEDS_JSON", "").strip()
    if env_json:
        try:
            return json.loads(env_json)
        except ValueError:
            print("متغيّر CATALOG_FEEDS_JSON ليس JSON صالحًا — لم يُقرأ منه شيء.")   # لا يُطبع المحتوى أبدًا
            return {}
    if IN_CI:
        return {}   # لا رجوع إلى واجهة سناب على الخادم: لا رموز سناب هناك
    if os.path.exists(SOURCES):
        return json.load(open(SOURCES, encoding="utf-8"))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import utm_snap as u
    toks = u.tokens()
    src = {}
    for key, (name, acc) in u.ACCOUNTS.items():
        tok = u.token_for(acc, toks)
        if not tok:
            continue
        sc0, j0 = u.get(f"/adaccounts/{acc}", tok)
        org = ((j0.get("adaccounts") or [{}])[0].get("adaccount") or {}).get("organization_id")
        if not org:
            continue
        sc, j = u.get(f"/organizations/{org}/catalogs", tok)   # الكتالوجات تحت المنظمة لا الحساب
        for c in (j.get("catalogs") or []):
            cat = c.get("catalog") or {}
            sc2, j2 = u.get(f"/catalogs/{cat.get('id')}/product_feeds", tok)
            for f in (j2.get("product_feeds") or []):
                pf = f.get("product_feed") or {}
                url = (pf.get("schedule") or {}).get("url") or ""   # الرابط يسكن في schedule.url
                if url.startswith("http"):
                    src.setdefault(key, []).append({"catalog_id": cat.get("id"), "name": cat.get("name"),
                                                    "feed_id": pf.get("id"), "feed": pf.get("name"),
                                                    "currency": pf.get("default_currency"), "url": url})
    if src:
        json.dump(src, open(SOURCES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("كُتبت مصادر الملفات في build" + chr(92) + "catalog_feeds.json (محلي، يحوي المقطع السرّي)")
    return src


def fetch(url):
    """ملف سلة المصدر. على الجهاز نسخة واحدة مشتركة مع حارس المخزون نصف ساعة (P-4321)، وعلى GitHub تنزيل مباشر."""
    shared = None
    rg = getattr(feed_english, "_RG", None)
    if not IN_CI and rg is not None:
        dash = os.path.dirname(os.path.abspath(rg.__file__))
        if dash not in sys.path:
            sys.path.append(dash)
        try:
            from salla_feed_raw import shared
        except ImportError:
            shared = None
    if shared is None:
        r = _download(url)
        r.raise_for_status()
        return r.content
    return shared(url, lambda: _download(url))


def _download(url):
    rg = getattr(feed_english, "_RG", None)      # المادة 248: ملف سلة المصدر على نطاق المتجر يمرّ بحاكم القراءة
    store = rg.acquire(url, "catalog_feed_proxy.py") if rg is not None else None
    r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
    if rg is not None:
        rg.report(store, r.status_code, "catalog_feed_proxy.py", r)
    return r


def safe_error(e):
    """وصف الخطأ بلا رابط: رسائل requests تحوي الرابط كاملًا بمقطعه السرّي،
    وسجلّات Actions في المستودع العام يراها أي أحد."""
    resp = getattr(e, "response", None)
    code = f" {resp.status_code}" if resp is not None else ""
    return type(e).__name__ + code

# الوحدات المتخصصة (حارس الأداء 2026-12-03: قُسّم الملف من 787 سطرًا بلا تغيير في السلوك)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fp_clean import CLEAN, DESC_MAX, G, _num, _drop_bad_sale, clean_item, CLAIMS_IDS, CLAIM_RE, DESC_OVERRIDE, strip_claims, drop_origin  # noqa: E402,F401
from fp_enrich import (FAMILIES, SEASONS, FREE_SHIP_STORES, PERF_TIERS, UNIT_RE, COUNT_RE, _text, _price_band,  # noqa: E402,F401
                       _unit_measure, PROMO_HEADS, PROMO_RE, YEARS_RE, owner_facts, trim_promo, _load_skus,
                       enrich_google, MERCHANT_IMAGES, merchant_image_overrides, add_category, in_trial)
from fp_images import EXTRA_IMAGES, STORE_IMAGES, MAX_EXTRA_IMAGES, _img_key, _json_store, extra_image_links  # noqa: E402,F401
from fp_titles import (TITLE_UNITS, TITLE_PROMO, PURE_HONEY, NOT_PURE, BRAND_SHORT, TITLE_MAX, better_title,  # noqa: E402,F401
                       improve_titles, SUPPLEMENT_STORES, supplement_xml)
from fp_lang import _meta_language_override  # noqa: E402,F401
import fp_lang  # noqa: E402


def write_translation_guard(rows):
    """حارس الترجمة (المادة 61 البند 9): التفصيل في fp_lang."""
    fp_lang.write_translation_guard(rows, BUILD)


# توحيد اسم الماركة في ملفات المتجر كلها (M-25، P-merchant-018، اعتماد المالك 2026-09-30).
# اسم المتجر يُكتب بصيغ مختلفة في سلة، فتراه المنصات ماركات متعددة. والماركة الأجنبية الحقيقية تبقى (المادة 59).
BRAND_FIX = {"asal": {"شركة عسل الجبال": "عسل الجبال", "عروض العسل": "عسل الجبال"}}


def rewrite(xml_bytes, suffix, clean=False, claims_ids=(), enrich=None, store=None, platform=None):
    """يعيد (xml جديد، عدد المنتجات، عدد الروابط المعدَّلة). enrich = مفتاح المتجر لإثراء ملف جوجل."""
    root = safe_fromstring(xml_bytes)
    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    # المنتج بلا صورة ترفضه المنصات كلها، فيُستبعد من الملف الوسيط (القرار P-hayala-google-003).
    parent = {c: p for p in root.iter() for c in p}
    kept = []
    for it in items:
        img = it.find("{http://base.google.com/ns/1.0}image_link")
        if img is None:
            img = it.find("image_link")
        # صور خادم النظام المحاسبي fgateit.com ترجع خطأ 500، فترفضها المنصات (البند P-asal-merchant-003).
        if img is None or not (img.text or "").strip().startswith("http") or "fgateit.com" in img.text:
            parent[it].remove(it)
        else:
            kept.append(it)
    items = kept
    changed = 0
    for it in items:
        for tag in ("link", "{http://base.google.com/ns/1.0}link", "mobile_link",
                    "{http://base.google.com/ns/1.0}mobile_link"):
            el = it.find(tag)
            if el is not None and (el.text or "").startswith("http"):
                el.text = add_params(el.text.strip(), suffix)
                changed += 1
    fix = BRAND_FIX.get(store) or {}
    for it in (items if fix else ()):
        for tag in (G + "brand", "brand"):
            el = it.find(tag)
            if el is not None and (el.text or "").strip() in fix:
                el.text = fix[el.text.strip()]
    if claims_ids:
        n = m = 0
        for it in items:
            gid = it.find(G + "id")
            pid = (gid.text or "").strip() if gid is not None else ""
            if pid not in claims_ids:
                continue
            new = DESC_OVERRIDE.get(pid)
            d = it.find(G + "description")
            if new and d is not None:
                d.text = new           # وصف مكتوب بلا ادّعاءات (البند P-asal-meta-005)
                m += 1
            else:
                n += strip_claims(it)
        print(f"   وصف بديل: {m} منتج · ادّعاءات صحية حُذفت: {n} جملة")
    fixed = sum(owner_facts(it, store) for it in items)
    if fixed:
        print(f"   تصحيح السنوات: {fixed} منتج")
    gone = sum(drop_origin(it) for it in items)
    if gone:
        print(f"   سطر المنشأ حُذف من الإعلان: {gone} منتج")
    if enrich and not clean:   # سعر التخفيض غير الأقل في كل ملفات جوجل (M-43، P-merchant-019)
        for it in items:
            _drop_bad_sale(it)
    if clean:
        res = [clean_item(it) for it in items]
        print(f"   تنظيف: وصف قُصّ {sum(c for c, _ in res)} · خصم غير صالح حُذف {sum(x for _, x in res)}")
    if enrich:
        n = enrich_google(items, enrich)
        print("   إثراء: " + " · ".join(f"{k} {v}" for k, v in n.items()))
    if platform in ("snap", "meta") and store:
        for it in items:            # سعر تخفيض يساوي السعر لا يعني شيئًا، وسناب يحذّر منه. وما خالفه لا يُمسّ
            s = _num(_text(it, "sale_price"))
            if s is not None and s == _num(_text(it, "price")) and in_trial(store, _text(it, "id")):
                _drop_bad_sale(it)
        k = add_category(items, store)
        if k:
            print(f"   تصنيف جوجل: {k}")
    if platform in ("google", "snap") and store:
        k = extra_image_links(items, store)
        if k:
            print(f"   صور إضافية: {k}")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), len(items), changed


def main():
    check = "--check" in sys.argv
    os.makedirs(OUT, exist_ok=True)
    sources = load_sources()
    if not sources:
        print("لا مصادر ملفات معروفة — شغّل catalog_audit_snap_meta.py أولًا أو اكتب build\\catalog_feeds.json")
        return
    report = {"as_of": dt.date.today().isoformat(), "params": PARAMS, "files": []}
    ar_google = {}
    ar_platform = {}   # ملفات ميتا وسناب العربية، لتوليد نسخها الإنجليزية (المادة 61، المرحلة 5)
    for store, feeds in sources.items():
        for i, f in enumerate(feeds):
            if f.get("retired"):  # مصدر متقاعد: يُتخطّى ويبقى ترقيم الملفات كما هو
                continue
            try:
                raw = fetch(f["url"])
            except Exception as e:
                print(f"[{store}] {f.get('name')}: تعذّر التحميل — {safe_error(e)}")
                report["files"].append({"store": store, "name": f.get("name"), "error": safe_error(e)})
                continue
            for platform, suffix in PARAMS.items():
                try:
                    out_xml, n_items, n_links = rewrite(raw, suffix, (store, platform) in CLEAN,
                                                        CLAIMS_IDS.get((store, platform), ()),
                                                        store if platform == "google" else None, store, platform)
                except Exception as e:
                    print(f"[{store}] {f.get('name')}: ملف غير صالح — {str(e)[:80]}")
                    break
                name = f"{store}-{i+1}-{platform}.xml"
                pub_xml = out_xml
                if platform == "google":     # العنوان المحسّن في الملف المنشور، واللغات من الأصل
                    pub_xml, n_t, smp = improve_titles(out_xml, store)
                    print(f"   عناوين محسّنة: {n_t}")
                    for a, b in smp[:3]:
                        print(f"      {a}  ←  {b}")
                    if store in SUPPLEMENT_STORES and i == 0:
                        sup, n_s = supplement_xml(pub_xml, out_xml, lambda pid, st=store: in_trial(st, pid))
                        sname = f"{store}-{i+1}-google-sup.xml"
                        if not check:
                            open(os.path.join(OUT, sname), "wb").write(sup)
                        print(f"[{store}] ملف تكميلي منتجات {n_s} → build\\feeds\\{sname}")
                        report["files"].append({"store": store, "platform": "google-sup", "file": sname,
                                                "products": n_s, "links": 0, "size_kb": round(len(sup) / 1024)})
                if not check:
                    open(os.path.join(OUT, name), "wb").write(pub_xml)
                print(f"[{store}] {platform:<7} منتجات {n_items} · روابط معدَّلة {n_links} → build\\feeds\\{name}")
                report["files"].append({"store": store, "platform": platform, "file": name,
                                        "products": n_items, "links": n_links,
                                        "size_kb": round(len(out_xml) / 1024)})
                if platform == "google" and store in feed_english.STORES:
                    ar_google.setdefault(store, (i, out_xml))
                if platform in ("meta", "snap") and store in feed_english.STORES:
                    ar_platform.setdefault((store, platform), (i, out_xml))
    # ملفات جوجل للغات من ملف جوجل العربي (P-asal-merchant-008، المادة 61 البنود 7 إلى 9). فشلها لا يوقف العربي.
    if ar_google:
        for r in feed_english.build_all({st: x for st, (_, x) in ar_google.items()}):
            store, lang = r["store"], r["lang"]
            if r.get("error"):
                print(f"[{store}] google-{lang}: تعذّر البناء — {r['error']}")
                continue
            idx = ar_google[store][0]
            report.setdefault("translations", []).append({
                "store": store, "lang": r["mlang"], "total": r["kept"] + len(r["excluded"]), "translated": r["kept"],
                "fetched": r["info"]["fetched"], "stopped": r["info"]["stopped"],
                # عيوب الترجمة التي استبعدت منتجًا بعد جلب نصه (الأرقام والموسم وغير المترجم)، لا «لم تُجلب بعد»
                "defects": sum(1 for _, w in r["excluded"] if not w.startswith("لا صفحة")),
                # منتج بلا صفحة لغة محفوظة إطلاقًا: لم يُفحص نصه فعلًا (يدخل «غير المفحوص» وحده عند توقف الجلب)
                "no_page": sum(1 for _, w in r["excluded"] if w.startswith("لا صفحة")),
                "published": bool(r["kept"])})
            name = f"{store}-{idx+1}-google-{r['mlang']}.xml"
            info = r["info"]
            if not r["kept"]:      # لغة بلا منتج مترجم: لا ملف فارغ يُنشر ولا يُرسل إلى Merchant
                print(f"[{store}] google-{lang} منتجات 0 · مستبعد {len(r['excluded'])} · صفحات حُدّثت {info['fetched']}"
                      + (f" (توقف: {info['stopped']})" if info["stopped"] else "") + " · بلا ملف")
                continue
            if not check:
                open(os.path.join(OUT, name), "wb").write(r["xml"])
            print(f"[{store}] google-{lang} منتجات {r['kept']} · مستبعد {len(r['excluded'])} · صفحات حُدّثت "
                  f"{info['fetched']}" + (f" (توقف: {info['stopped']})" if info["stopped"] else "")
                  + f" → build/feeds/{name}")
            report["files"].append({"store": store, "platform": f"google-{r['mlang']}", "file": name,
                                    "products": r["kept"], "links": r["kept"],
                                    "size_kb": round(len(r["xml"]) / 1024),
                                    "excluded": [{"id": p, "why": w} for p, w in r["excluded"]],
                                    "en_pages": info})
    # ملفات ميتا وسناب الإنجليزية: النص من كاش /en نفسه (بلا جلب جديد) والرابط /en مع وسم المنصة. فشلها لا يوقف العربي.
    if ar_platform:
        budget = feed_english.Budget(0)
        META_LOC = {"en": "en_XX", "hi": "hi_IN", "tl": "tl_XX", "id": "id_ID", "fr": "fr_XX", "tr": "tr_TR",
                    "zh": "zh_CN", "es": "es_XX", "it": "it_IT", "pt": "pt_BR", "ur": "ur_PK"}
        for (store, platform), (idx, xml_in) in ar_platform.items():
          for lang, mlang, script in feed_english.LANGS:     # كل اللغات لكتالوجي ميتا وسناب (أمر المالك 2026-10-11)
            try:
                feed_english.PLATFORM = platform
                xml_en, kept, excluded, _ = feed_english.build(xml_in, store, lang, budget, mlang, script)
                feed_english.PLATFORM = "google"
            except Exception as e:  # noqa: BLE001
                print(f"[{store}] {platform}-{mlang}: تعذّر البناء — {type(e).__name__}: {str(e)[:80]}")
                continue
            if platform == "meta":   # ميتا: ملف لغة (override) فيه المعرّف والنص والرابط وحدها، بلا سعر ولا توفر (شرط ميتا)
                xml_en = _meta_language_override(xml_en, META_LOC.get(mlang, mlang))
            name = f"{store}-{idx+1}-{platform}-{mlang}.xml"
            if not kept:
                print(f"[{store}] {platform}-{mlang} منتجات 0 · مستبعد {len(excluded)} · بلا ملف")
                continue
            if not check:
                open(os.path.join(OUT, name), "wb").write(xml_en)
            print(f"[{store}] {platform}-{mlang} منتجات {kept} · مستبعد {len(excluded)} → build/feeds/{name}")
            report["files"].append({"store": store, "platform": f"{platform}-{mlang}", "file": name,
                                    "products": kept, "links": kept, "size_kb": round(len(xml_en) / 1024),
                                    "excluded": [{"id": p, "why": w} for p, w in excluded]})
    if report.get("translations") and not check:
        write_translation_guard(report["translations"])
    json.dump(report, open(os.path.join(BUILD, "catalog_feed_proxy.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("\nالملفات جاهزة في build\\feeds. تبقّى نشرها على رابط https ثابت وتوجيه المنصة إليه.")
    print("كُتب: build\\catalog_feed_proxy.json")


if __name__ == "__main__":
    main()
