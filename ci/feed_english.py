# -*- coding: utf-8 -*-
r"""ملف جوجل الإنجليزي لـMerchant Center (البند P-asal-merchant-008، أمر المالك 2026-09-27).

لماذا: ملف سلة للمنصات عربي فقط حتى برابط /en، والمالك يريد منتجات إنجليزية حقيقية في
Merchant Center عسل الجبال. فنأخذ ملف جوجل العربي بعد معالجته (السعر والتوفر والصور وروابط
التتبع والتسميات كما هي)، ونضع مكان العنوان والوصف نصّ صفحة المنتج الإنجليزية /en في المتجر،
ونحوّل الرابط إلى /en. المصدر في Merchant له لغة en، فيبقى الملف العربي كما هو.

المنتج يُستبعد من الملف الإنجليزي إن كان عنوانه أو وصفه في صفحة /en عربيًّا (بلا ترجمة)،
أو كان في عنوانه الإنجليزي موسم يخالف موسم العنوان العربي (ترجمة قديمة)، أو كانت أرقام العنوان
العربي غائبة عن الإنجليزي (وزن أو عدد قديم). ويعود وحده متى أصلحت جلسة store-asal ترجمته.

نصوص /en تُحفظ في en_texts.json داخل مستودع الملفات، ويُحدَّث منها ما مضى عليه يوم، بحدّ
140 صفحة في كل تشغيل؛ لأن واجهة سلة تردّ 429 بعد نحو 300 طلب سريع. عند 429 يتوقف التحديث
ويبقى النص المحفوظ.
"""
import functools, json, os, re, sys, time, html, threading, datetime as dt
import xml.etree.ElementTree as ET
from defusedxml.ElementTree import fromstring as safe_fromstring
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_labels_i18n as LBL   # ترجمة التسميات (2026-10-11)
# الوحدات بجواره (تقسيم حارس الأداء، 2026-12-25). وكل وحدة جديدة تُضاف إلى .gitignore، وإلا فشل ناشر GitHub
from fe_checks import _arabic_share, _missing_numbers, _mixed_en, _same_text, _script_ok, _season, _season_ar  # noqa: E402
from fe_names import BRAND_L, EN_BRAND, en_product_type  # noqa: E402
from fe_text import AR, clean_desc, clean_title, drop_arabic  # noqa: E402
G = "{http://base.google.com/ns/1.0}"
REPO = os.environ.get("FEEDS_REPO_DIR") or r"C:\ads-api\feeds_repo"
CACHE = os.path.join(REPO, "en_texts.json")          # كاش الإنجليزية (اسمه القديم باقٍ)


def _load_stores():
    """نطاقات المتاجر بترتيب البناء، من ci/data/stores.json (تصدير غير سرّي من سجل المتاجر، P-merchant-025).
    لا معرّف مكتوبًا في الكود. وغيابه أو فساده يوقف التشغيل قبل أي توليد أو نشر."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "stores.json")
    try:
        stores = json.load(open(path, encoding="utf-8"))["stores"]
        return {k: "https://" + v["domain"] for k, v in stores.items()}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"تعذّرت قراءة {path}: {type(e).__name__}. صدّره بـ: python dashboard/publish_feeds.py --export-stores") from e


STORES = _load_stores()   # المتجر ← رابطه؛ ترتيب المفاتيح = ترتيب بناء الملفات
# اللغات بترتيب المادة 61 البند 3: (رمز سلة في الرابط، رمز Merchant في اسم الملف ولغة المحتوى، النظام الكتابي)
# الأردية خارج القائمة: Merchant يرفض ur لغة محتوى (INVALID، 2026-10-11)، فلا مصدر لها ولا تُهدر عليها طلبات الجلب.
LANGS = [("en", "en", "latin"), ("hi", "hi", "devanagari"), ("tl", "tl", "latin"),
         ("ind", "id", "latin"), ("fr", "fr", "latin"), ("tr", "tr", "latin"), ("zh", "zh", "cjk"), ("es", "es", "latin"), ("ur", "ur", "arabic")]   # الإيطالية والبرتغالية خارج الطلب مؤقتًا (أمر المالك 2026-10-11): أعدهما: ("it","it","latin"), ("pt","pt","latin")
UNTRANSLATED_RECHECK_HOURS = 48   # صفحة لغة لم تُترجم بعد (نصها = العربي) لا تُجلب أكثر من مرة كل يومين
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_FETCH = int(os.environ.get("FEEDS_MAX_FETCH") or 260)   # حد طلبات واحد لكل تشغيل موزّع على كل المتاجر واللغات (سلة تردّ 429 بعد نحو 300)
FRESH_HOURS = int(os.environ.get("FEEDS_FRESH_HOURS") or 72)   # كان 24: نحو 5000 صفحة لغة يوميًّا تستهلك ميزانية حاكم القراءة (المادة 248) فيتوقف حارس الترجمة وفحص السيو بـBlocked؛ والصفحة المترجمة نادرًا ما تتغير
# الفاصل بين صفحتين: 0.3 ثانية في GitHub، و1.5 على الجهاز لأن القراءة من شبكة المكتب تثير تحدي Cloudflare
# لعنوانها كله فيرى المالك والفريق «التحقق البشري» بدل المتجر (P-2207، 2026-12-05)
PACE_S = float(os.environ.get("FEEDS_PACE_S") or (0.3 if os.environ.get("GITHUB_ACTIONS") else 1.5))


# متاجر تأتي نصوص لغاتها من ترجماتنا المحلية لا من جلب صفحاتها (إنصاف: Cloudflare يحجب الجلب الآلي بـ403،
# والنصوص يكتبها dashboard/insaf_desc.py feedtexts في كاش اللغة نفسه، المادة 272). فلا تُجلب صفحاتها أبدًا.
LOCAL_TEXT_STORES = {"insaf"}
PLATFORM = "google"   # يضبطه catalog_feed_proxy قبل بناء ملفات ميتا وسناب
# استبعاد منتج بعينه من منصة ولغة بعينهما فقط (ci/data/platform_exclusions.json، مفتاحه "<منصة>:<متجر>:<لغة>").
# أمر المالك 2026-10-11: لا يُستبعد منتج من كل الحملات والكتالوجات والفيدات، بل من الملف الذي رفضته منصته وحده.
try:
    PLATFORM_EXCLUDE = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "platform_exclusions.json"), encoding="utf-8"))
except (OSError, ValueError):
    PLATFORM_EXCLUDE = {}
# تصحيح عنوان منتج بعينه في لغة بعينها (ci/data/title_fix.json، مفتاحه "<متجر>:<لغة>:<المعرّف>").
# السبب (خطة Merchant 2026-10-19): رفض جوجل «Mélange royal» و«Racikan» بسياسة التبغ لغياب كلمة العسل،
# و«Honey Drink» بسياسة الكحول. يُطبَّق على صفحة مترجمة موجودة فقط، وتمرّ عليه فحوص اللغة كلها.
try:
    TITLE_FIX = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "title_fix.json"), encoding="utf-8"))
except (OSError, ValueError):
    TITLE_FIX = {}


def _now():
    return dt.datetime.now(dt.timezone.utc)


IDENT_FIELDS = {"mpn", "gtin", "id", "item_group_id", "sku"}   # معرّفات لا نص يُترجم


def cache_path(lang):
    """كاش مستقل لكل لغة: en_texts.json للإنجليزية، وtexts_<لغة>.json لغيرها."""
    return CACHE if lang == "en" else os.path.join(REPO, f"texts_{lang}.json")


def load_cache(lang="en", strict=False):
    """يقرأ كاش اللغة. يعيد المحاولة 5 مرات، لأن القراءة تفشل في ويندوز أثناء os.replace من عملية أخرى.
    strict: إن بقي الملف موجودًا ولم يُقرأ يرفع الخطأ بدل {}، فلا يُحفظ فوقه كاش ناقص
    (حادثة 2026-12-04 01:00: فُرّغ texts_ind.json كله وضاعت نصوص إنصاف المحلية، P-2277)."""
    path = cache_path(lang)
    err = None
    for i in range(5):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            err = e
            time.sleep(1 + i)
    if strict:
        raise RuntimeError(f"تعذّرت قراءة {path}: {err}")
    return {}


_SAVE = threading.RLock()   # القراءة والدمج والكتابة خطوة واحدة بين خيوط المتاجر الأربعة


def save_cache(cache, lang="en"):
    """يكتب ملف اللغة كاملًا ثم يضعه مكان القديم. الاسم المؤقت لكل عملية وخيط وحده، والاستبدال يُعاد:
    ويندوز يرفضه وعملية أخرى تقرأ الملف، فكان ملف اللغة لا يُبنى تلك الساعة (129 مرة حتى 2026-12-22)."""
    path = cache_path(lang)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))     # كتابة واحدة، لا كتابة لكل حقل
    for i in range(12):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 11:
                os.remove(tmp)
                raise
            time.sleep(0.1 * (i + 1))


def merge_save(cache, store, before, lang="en"):
    """يحفظ ما جلبته الدفعة وحده (ما تغيّر عن before) فوق نسخة القرص الحالية، ويعيد النسخة المدموجة.
    الحفظ الكامل كان يمسح تعديلًا يدويًّا للكاش جرى أثناء الجلب (P-1623، 2026-11-29)."""
    got = {p: e for p, e in cache.get(store, {}).items() if before.get(p) != e}
    with _SAVE:
        try:
            disk = load_cache(lang, strict=True)
        except RuntimeError as e:   # لا حفظ فوق ملف لم يُقرأ: الدفعة تضيع وتُجلب في الجولة التالية
            print("⚠️ لم يُحفظ الكاش:", e, file=sys.stderr)
            return cache
        disk.setdefault(store, {}).update(got)
        if got:                     # لا جديد = لا إعادة كتابة للملف كله
            save_cache(disk, lang)
    return disk


def parse_page(text):
    """يعيد (العنوان، وصف HTML) من صفحة المنتج الإنجليزية."""
    title = ""
    for m in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', text, re.S):
        try:
            j = json.loads(m)
        except ValueError:
            continue
        for node in j.get("@graph", [j]) if isinstance(j, dict) else []:
            if isinstance(node, dict) and node.get("@type") == "Product" and node.get("name"):
                title = node["name"]
                break
        if title:
            break
    if not title:
        og = re.search(r'<meta property="og:title" content="([^"]*)"', text)
        title = html.unescape(og.group(1)).split(" | ")[0] if og else ""
    body = re.search(r'<article[^>]*id="more-content"[^>]*>(.*?)</article>', text, re.S)
    return html.unescape(title).strip(), (body.group(1) if body else "")


try:      # حاكم القراءة (المادة 248) متاح على جهاز المشروع فقط؛ في CI بلا حاكم يبقى السلوك القديم
    import importlib.util as _iu
    _gp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "dashboard", "read_governor.py")
    if os.path.isfile(_gp):
        _sp = _iu.spec_from_file_location("read_governor", _gp)
        _RG = _iu.module_from_spec(_sp)
        _sp.loader.exec_module(_RG)
    else:
        _RG = None
except Exception:  # noqa: BLE001
    _RG = None


# نصوص قرأها الجهاز من سلة بالـAPI (2026-12-22): لقطة كل لغة (dashboard/content_snap.py، مرة في اليوم)، وما كُتب بعدها (سجل content_write).
# كانت الترجمة الجديدة تنتظر 48 ساعة حتى تُقرأ صفحتها، وترجمة إنصاف (LOCAL_TEXT_STORES) لا تصل الملف أبدًا. وعلى GitHub لا ملف، فلا أثر.
SALLA_SNAP = os.environ.get("FEEDS_SALLA_SNAP") or r"D:\ads-api-data\content_audit\snap"
SALLA_LOG = os.environ.get("FEEDS_SALLA_LOG") or r"D:\ads-api-data\content_write\log.jsonl"
SNAP_MARGIN = dt.timedelta(minutes=30)      # وقت اللقطة وقت نهاية سحبها، وأول منتج فيها قُرئ قبله بدقائق


def _utc(s):
    return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc)


@functools.lru_cache(maxsize=1)
def _log_rows(path, mtime_ns, size):
    """{(المتجر، اللغة): [(المنتج، الاسم، الوقت)]} من سجل الكتابة بقراءة واحدة. كان كل متجر ولغة يقرأ الملف كله: 36 قراءة في كل بناء (2026-12-25).
    الوقت والحجم في المفتاح، فالسجل الذي تغيّر يُقرأ من جديد."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if '"name"' not in line:
                continue
            try:
                r = json.loads(line)
                if not r.get("ok") or "name" not in (r.get("fields") or []):
                    continue
                info, at, pid = r.get("info") or {}, _utc(r["at"]), str(r["id"])
                name = (info.get("name") or (info.get("new") or {}).get("name") or "").strip()
                if name:
                    out.setdefault((r.get("store"), r.get("lang")), []).append((pid, name, at))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return out


@functools.lru_cache(maxsize=None)
def salla_texts(store, lang):
    """{المنتج: (الاسم، الوصف أو None، الوقت)}: الأحدث من لقطة سلة وسجل الكتابة. ما غاب أو تلف منهما يُتخطى."""
    out = {}
    try:
        with open(os.path.join(SALLA_SNAP, f"{store}.{lang}.json"), encoding="utf-8") as f:
            d = json.load(f)
        at = _utc(d["at"]) - SNAP_MARGIN
        for pid, x in d["products"].items():
            if (x.get("name") or "").strip():
                out[str(pid)] = (html.unescape(x["name"]).strip(), x.get("description") or None, at)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        out = {}
    try:
        st = os.stat(SALLA_LOG)
        rows = _log_rows(SALLA_LOG, st.st_mtime_ns, st.st_size).get((store, lang), ())
    except OSError:
        rows = ()
    for pid, name, at in rows:
        if pid not in out or out[pid][2] < at:
            out[pid] = (name, None, at)
    return out


def untranslated_title(title, ar_title, lang):
    return title == ar_title or bool(lang != "ur" and AR.search(title)) or (lang == "ur" and _same_text(title, ar_title))


def adopt(store, lang, cache, ar_titles):
    """يضع في كاش اللغة نص سلة الأحدث منه. ونص سلة بلا ترجمة لا يغلب ترجمة محفوظة: الحكم فيه لقراءة الصفحة. يعيد عدد العناوين المتغيرة."""
    sc, n = cache.setdefault(store, {}), 0
    for pid, (name, desc, at) in salla_texts(store, lang).items():
        e = sc.get(pid) or {}
        if pid not in ar_titles or e.get("gone") or (e.get("at") and _utc(e["at"]) >= at) or untranslated_title(name, ar_titles[pid], lang):
            continue        # الصفحة الغائبة (404) لا يعيدها إلا قراءة الصفحة نفسها
        old = e.get("title") or ""
        new = dict(e)
        new["title"] = old if " ".join(old.split()) == " ".join(name.split()) else name
        new["at"] = at.isoformat(timespec="seconds")
        if desc and store not in LOCAL_TEXT_STORES:      # وصف إنصاف محلي منقّى من ملفه (insaf_desc.py feedtexts)
            new["desc"] = desc
        sc[pid] = new
        n += new["title"] != old
    return n


class Budget:
    """حد طلبات مشترك بين المتاجر واللغات في التشغيل الواحد، وتوقف مشترك عند أول 429."""
    def __init__(self, n=MAX_FETCH):
        self.left, self.stop_by = n, {}      # التوقف لكل متجر: 429 في متجر لا يوقف جلب غيره (2026-10-08)

    @property
    def stop(self):
        return next(iter(self.stop_by.values()), None)


DUE_FILE = os.environ.get("FEEDS_DUE_FILE") or ""
_DUE = []


def note_due(store, lang, ids):
    """يكتب صفحات اللغة المستحقة في ملف: [[المتجر، اللغة، رقم المنتج]]. وأول كتابة في العملية تمسح قائمة التشغيل السابق."""
    with _SAVE:
        _DUE.extend([store, lang, str(p)] for p in ids)
        with open(DUE_FILE, "w", encoding="utf-8") as f:
            json.dump(_DUE, f)


def refresh(store, ids, cache, lang="en", budget=None, ar_titles=None):
    """يحدّث نصوص صفحات اللغة لما مضى عليه يوم أو لم يُجلب. يعيد (المحدَّث، سبب التوقف أو None).
    صفحة لغة نصها هو العربي نفسه (لم تُترجم) تُعاد بعد 48 ساعة لا يوميًّا، توفيرًا للحد."""
    budget = budget or Budget()
    if store in LOCAL_TEXT_STORES:
        return 0, None
    if budget.stop_by.get(store):
        return 0, budget.stop_by[store]
    base = STORES[store]
    sc = cache.setdefault(store, {})
    now = _now()
    ar_titles = ar_titles or {}

    def age(pid):
        at = (sc.get(pid) or {}).get("at")
        return dt.datetime.fromisoformat(at) if at else dt.datetime.min.replace(tzinfo=dt.timezone.utc)

    def hours(pid):
        e = sc.get(pid) or {}
        same = bool(e.get("title")) and lang != "en" and e["title"].strip() == (ar_titles.get(pid) or "").strip()
        return UNTRANSLATED_RECHECK_HOURS if same else FRESH_HOURS

    due = sorted((p for p in ids if age(p) < now - dt.timedelta(hours=hours(p))), key=age)[:budget.left]
    if DUE_FILE:      # الجهاز لا يقرأ الصفحات: يكتب المستحق، وتقرؤه خوادم GitHub (dashboard/cloud_texts.py، P-4321)
        budget.left -= len(due)
        note_due(store, lang, due)
        return 0, None
    s = requests.Session()
    s.headers["User-Agent"] = UA
    done = 0
    for pid in due:
        url = f"{base}/{lang}/x/p{pid}"
        gstore = None
        try:
            if _RG is not None:      # المادة 248: كل طلب لنطاق متجر يمرّ بحاكم القراءة (تهدئة وميزانية مشتركتان)
                gstore = _RG.acquire(url, "feed_english.py")
            r = s.get(url, timeout=30)   # سلة تصل إلى المنتج بمعرّفه أيًّا كان المقطع قبله
            if _RG is not None:
                _RG.report(gstore, r.status_code, "feed_english.py")
        except requests.RequestException as e:      # Blocked (تهدئة الحاكم) منها: غير معروف لا فشل
            budget.stop_by[store] = type(e).__name__
            break
        if r.status_code == 429 or (r.status_code == 200 and not r.url.rstrip("/").endswith(f"/p{pid}")):
            budget.stop_by[store] = f"{r.status_code} {r.url[:40]}"
            break
        if r.status_code in (404, 410):
            sc[pid] = {"gone": True, "at": _now().isoformat(timespec="seconds")}
        elif r.status_code == 200:
            r.encoding = "utf-8"
            title, body = parse_page(r.text)
            if title:
                sc[pid] = {"title": title, "desc": body, "at": _now().isoformat(timespec="seconds")}
        else:
            budget.stop_by[store] = str(r.status_code)
            break
        done += 1
        budget.left -= 1
        time.sleep(PACE_S)
    return done, budget.stop_by.get(store)


def build(xml_bytes, store, lang="en", budget=None, mlang=None, script="latin"):
    """يعيد (xml اللغة، عدد المنتجات، قائمة المستبعد [(المعرّف، السبب)], ملخص التحديث).
    en: السلوك الأصلي كما هو. وغير الإنجليزية: وصف المنتج = عنوانه المترجم (فلا تمرّ ادّعاءات الشحن والصحة
    بلا فاحص للغة، حتى يُبنى فاحص كل لغة)، والمنتج يُستبعد إن لم يُترجم عنوانه."""
    cache = load_cache(lang)
    root = safe_fromstring(xml_bytes)
    items = root.findall(".//item")
    ids = [(it.findtext(G + "id") or "").strip() for it in items]
    ar_t = {pid: (it.findtext(G + "title") or it.findtext("title") or "").strip() for it, pid in zip(items, ids)}
    before = dict(cache.get(store, {}))
    from_salla = adopt(store, lang, cache, ar_t)
    fetched, stop = refresh(store, [i for i in ids if i], cache, lang, budget, ar_t)
    try:
        cache = merge_save(cache, store, before, lang)
    except PermissionError as e:   # النصوص كلها في الذاكرة: الملف يُبنى بها، والدفعة تُجلب في الجولة التالية (P-3693، 6 ملفات سقطت 12-22 09:00)
        print(f"⚠️ لم يُحفظ كاش {lang} ({store}): {type(e).__name__}، والملف يُبنى من الذاكرة", file=sys.stderr)
    sc = cache.get(store, {})
    parent = {c: p for p in root.iter() for c in p}
    excluded, kept, untranslated = [], 0, set()
    for it, pid in zip(items, ids):
        e = sc.get(pid) or {}
        ar_title = ar_t[pid]
        ar_season = (it.findtext(G + "custom_label_1") or _season_ar(ar_title)).strip()
        title = (e.get("title") or "").strip()
        if title:
            title = TITLE_FIX.get(f"{store}:{lang}:{pid}", title)
        if lang == "en":
            desc = clean_desc(e.get("desc"), title) if title else ""
            if 0 < _arabic_share(desc) <= 0.05:       # وما زاد فوصف بلا ترجمة يُستبعد كما كان
                desc = drop_arabic(desc, title)
        else:
            desc = title
        en_season = _season(title) if lang == "en" else None
        if e.get("gone") or not title:
            why = "لا صفحة محفوظة بعد للغة " + lang
        elif title == ar_title or (lang != "ur" and AR.search(title) and lang != "ar")                 or (lang == "ur" and _same_text(title, ar_title)):
            why = "العنوان بلا ترجمة"
        elif not _script_ok(script, title):
            why = "العنوان بغير نظام اللغة"
        # المفتاح يقبل رمز سلة (ind) ورمز Merchant (id): استبعاد google:areesh:id بقي بلا أثر من 11-05 إلى 11-22 لهذا (P جديدة)
        elif pid in (PLATFORM_EXCLUDE.get(f"{PLATFORM}:{store}:{lang}") or ())                 or pid in (PLATFORM_EXCLUDE.get(f"{PLATFORM}:{store}:{mlang}") or ()):
            why = "منتج رفضته المنصة في هذا الملف وحده"
        elif lang in ("tl", "id", "fr", "tr", "es", "it", "pt") and _mixed_en(lang, title) >= 1                 and lang != "fr" or (lang in ("fr", "tr", "es", "it", "pt") and _mixed_en(lang, title) >= 2):
            why = "ترجمة مختلطة بكلمات إنجليزية"
        elif lang == "en" and _arabic_share(desc) > 0.05:
            why = "الوصف بلا ترجمة"
        elif en_season and en_season != ar_season:
            why = f"موسم العنوان الإنجليزي ({en_season}) يخالف العربي ({ar_season})"
        elif _missing_numbers(ar_title, title):
            why = "أرقام العنوان العربي غائبة عن الترجمة: " + " ".join(sorted(_missing_numbers(ar_title, title)))
        else:
            why = None
        if why:
            excluded.append((pid, why))
            parent[it].remove(it)
            continue
        title = clean_title(title, lang)          # كل اللغات، لا الإنجليزية وحدها (2026-11-29)
        if lang != "en":
            desc = title
        for tag, value in (("title", title[:150]), ("description", desc[:4900])):
            el = it.find(G + tag)
            if el is None:
                el = it.find(tag)
            if el is None:
                el = ET.SubElement(it, G + tag)
            el.text = value
        brand = it.find(G + "brand")
        if brand is None:
            brand = ET.SubElement(it, G + "brand")
        brand.text = BRAND_L.get(lang, {}).get(store) or EN_BRAND[store]
        for pt in it.findall(G + "product_type"):
            en = en_product_type(pt.text) if lang == "en" else None
            if en:
                pt.text = en
            else:
                untranslated.add((pt.text or "").strip())
                it.remove(pt)
        for n in range(4):                       # التسميات بلغة الملف أو تُحذف (لا عربي في ملف لغة)
            el = it.find(G + f"custom_label_{n}")
            if el is not None:
                tv = LBL.translate(n, el.text, lang)
                if tv:
                    el.text = tv
                else:
                    untranslated.add(f"label{n}:" + (el.text or "").strip())
                    it.remove(el)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or "product"
        for tag in ("link", G + "link", "mobile_link", G + "mobile_link"):
            el = it.find(tag)
            if el is not None and el.text:
                # مقطع لاتيني من العنوان بدل المقطع العربي؛ سلة تصل إلى المنتج بمعرّفه، وتبقى معاملات التتبع
                q = el.text.strip().partition("?")
                el.text = f"{STORES[store]}/{lang}/{slug}/p{pid}" + (q[1] + q[2] if q[1] else "")
        if lang != "en":    # وصف من حقائق الملف بلغته وحدها: العنوان + العائلة (مترجمة) + الوزن؛ بلا ادّعاءات
            fam = (it.findtext(G + "custom_label_3") or "").strip()
            wt = (it.findtext(G + "shipping_weight") or "").strip()
            dsc = it.find(G + "description")
            if dsc is not None:
                dsc.text = (". ".join(x for x in (title.rstrip(". "), fam, wt) if x) + ".")[:4900]
        # حقول المعرّفات (mpn وgtin وid) لا يقرؤها العميل، فالعربي فيها ليس «بلا ترجمة» ولا يستبعد المنتج.
        # حادثة 2026-10-12: mpn بمقطع رابط عربي (feed_reviews) أسقط 288 من 289 منتجًا في كل لغات عسل الجبال.
        bad = None if lang == "ur" else next((c.tag.replace(G, "") for c in it.iter() if c.text and AR.search(c.text)
                                              and c.tag.replace(G, "") not in IDENT_FIELDS), None)
        if bad:                                  # حارس النقاء: أي نص عربي في أي حقل يستبعد المنتج
            excluded.append((pid, "نص عربي في الحقل " + bad))
            parent[it].remove(it)
            continue
        kept += 1
    ch = root.find("./channel/link")                     # رابط القناة نفسها
    if ch is not None and ch.text:
        ch.text = re.sub(r"/ar/?$", "/" + lang, ch.text.strip())
    info = {"fetched": fetched, "from_salla": from_salla, "stopped": stop, "cached": len(sc),
            "untranslated_product_types": sorted(untranslated)}
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), kept, excluded, info


def build_all(google_xml):
    """google_xml: {المتجر: ملف جوجل العربي بايتات}. يبني ملف كل متجر ولغة بحد طلبات واحد مشترك.
    الترتيب: الإنجليزية لكل المتاجر (عسل الجبال ← هيالة ← عريش)، ثم باقي اللغات بترتيب المادة 61.
    يعيد قائمة {store, lang, mlang, xml, kept, excluded, info}؛ لغة بلا منتج مترجم واحد لا ملف لها."""
    budget = Budget()
    order = [s for s in STORES if s in google_xml]
    out = []
    for lang, mlang, script in LANGS:
        for store in order:
            try:
                xml, kept, excluded, info = build(google_xml[store], store, lang, budget, mlang, script)
            except Exception as e:  # noqa: BLE001
                out.append({"store": store, "lang": lang, "mlang": mlang, "error": f"{type(e).__name__}: {str(e)[:80]}"})
                continue
            out.append({"store": store, "lang": lang, "mlang": mlang, "xml": xml, "kept": kept,
                        "excluded": excluded, "info": info})
    return out
