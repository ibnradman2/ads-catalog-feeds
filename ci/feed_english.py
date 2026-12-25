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
from fp_enrich import SEASONS as AR_SEASONS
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
SCRIPT_RE = {"latin": re.compile(r"[A-Za-zÀ-ɏ]"), "arabic": re.compile(r"[؀-ۿ]"),
             "devanagari": re.compile(r"[ऀ-ॿ]"), "cjk": re.compile(r"[一-鿿]")}
UNTRANSLATED_RECHECK_HOURS = 48   # صفحة لغة لم تُترجم بعد (نصها = العربي) لا تُجلب أكثر من مرة كل يومين
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_FETCH = int(os.environ.get("FEEDS_MAX_FETCH") or 260)   # حد طلبات واحد لكل تشغيل موزّع على كل المتاجر واللغات (سلة تردّ 429 بعد نحو 300)
FRESH_HOURS = int(os.environ.get("FEEDS_FRESH_HOURS") or 72)   # كان 24: نحو 5000 صفحة لغة يوميًّا تستهلك ميزانية حاكم القراءة (المادة 248) فيتوقف حارس الترجمة وفحص السيو بـBlocked؛ والصفحة المترجمة نادرًا ما تتغير
# الفاصل بين صفحتين: 0.3 ثانية في GitHub، و1.5 على الجهاز لأن القراءة من شبكة المكتب تثير تحدي Cloudflare
# لعنوانها كله فيرى المالك والفريق «التحقق البشري» بدل المتجر (P-2207، 2026-12-05)
PACE_S = float(os.environ.get("FEEDS_PACE_S") or (0.3 if os.environ.get("GITHUB_ACTIONS") else 1.5))
AR = re.compile(r"[\u0600-\u06FF]")
LETTER = re.compile(r"[A-Za-z\u0600-\u06FF]")

# المواسم بالإنجليزية، بأسماء تسمية custom_label_1 العربية في catalog_feed_proxy.SEASONS
EN_SEASONS = [("اليوم الوطني", re.compile(r"national\s+day", re.I)),
              ("يوم التأسيس", re.compile(r"found(?:ation|ing)\s+day", re.I)),
              ("رمضان", re.compile(r"ramadan", re.I)),
              ("العيد", re.compile(r"\beid\b", re.I)),
              ("الشتاء", re.compile(r"winter", re.I))]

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

# العلامة الإنجليزية الموحدة بدل القيم العربية الثلاث (قرار المالك 2026-09-28، البند P-merchant-011)
EN_BRAND = {"asal": "Asal Aljebal", "areesh": "Areesh", "hayala": "Hayala", "insaf": "Insaf"}
# متاجر تأتي نصوص لغاتها من ترجماتنا المحلية لا من جلب صفحاتها (إنصاف: Cloudflare يحجب الجلب الآلي بـ403،
# والنصوص يكتبها dashboard/insaf_desc.py feedtexts في كاش اللغة نفسه، المادة 272). فلا تُجلب صفحاتها أبدًا.
LOCAL_TEXT_STORES = {"insaf"}
# علامة المتجر بحروف لغة الملف حين تكون غير لاتينية (أمر المالك 2026-10-11: لا بيانات بغير لغة الملف)
BRAND_L = {"ur": {"asal": "عسل الجبل", "areesh": "عریش", "hayala": "ہیالہ", "insaf": "انصاف"},
           "hi": {"asal": "असल अल-जबल", "areesh": "अरीश", "hayala": "हयाला", "insaf": "इंसाफ़"},
           "zh": {"asal": "阿萨尔·阿尔杰巴勒", "areesh": "阿里什", "hayala": "哈亚拉", "insaf": "Insaf"}}
# كلمات إنجليزية دخيلة في عناوين اللغات اللاتينية (ترجمة مختلطة تُستبعد حتى تُصلح)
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
MIXED_EN = re.compile(r"\b(the|with|and|of|for|honey|jar|jars|natural|pure|box|bottle|delivery|free|offer|gift)\b", re.I)
# كلمات من القائمة هي كلمات صحيحة في لغتها أو مستعارة فيها، فلا تُعدّ خلطًا (قياس 2026-12-22 على الملفات الحية: كانت
# تستبعد 147 عنوانًا فلبينيًّا و58 إسبانيًّا سليمًا لو عمل حد الكلمة بلا هذا الاستثناء، P-3824)
MIXED_OK = {"tl": {"natural", "honey", "box", "gift"}, "es": {"natural", "box"}, "id": {"box"}}
BRAND_PHRASES = re.compile(r"Honey Bros|Premium Manuka Honey|Manuka Honey|Black Seed Honey", re.I)


def _mixed_en(lang, title):
    """عدد الكلمات الإنجليزية الدخيلة في العنوان كما سيُنشر، بعد حذف عبارة العرض منه (وإلا استبعد «Free Delivery» منتجًا سليمًا، 2026-12-22)."""
    return sum(w.lower() not in MIXED_OK.get(lang, ()) for w in MIXED_EN.findall(BRAND_PHRASES.sub(" ", clean_title(title, lang))))


# نوع المنتج بالإنجليزية. القيمة الجديدة غير المترجمة يُحذف حقلها من الملف الإنجليزي وتُذكر في
# ملخص التشغيل، حتى لا يصل نص عربي إلى المصدر الإنجليزي.
EN_PRODUCT_TYPE = {
    "أعسال بالوزن": "Honey by Weight", "أصناف العسل": "Honey Varieties",
    "منتجات طبيعية": "Natural Products", "أعسال بلدية محلية": "Local Saudi Honey",
    "ربع كيلو": "Quarter Kilo (250 g)", "نصف كيلو": "Half Kilo (500 g)",
    "1 كيلو": "1 kg", "2 كيلو": "2 kg", "5 كيلو": "5 kg", "7 كيلو": "7 kg", "10 كيلو": "10 kg",
    "عسل سدر كشميري": "Kashmiri Sidr Honey", "عسل سدر حضرمي": "Hadrami Sidr Honey",
    "عسل سدر ملكي": "Royal Sidr Honey", "عسل سدر جبلي": "Mountain Sidr Honey",
    "عسل سدر بيشاوري": "Peshawari Sidr Honey", "عسل سدر طبيعي": "Natural Sidr Honey",
    "عسل سدر بالزنجبيل والليمون والكركم": "Sidr Honey with Ginger, Lemon and Turmeric",
    "أعسال بالشمع": "Honeycomb Honey", "أعسال بالجملة": "Wholesale Honey",
    "غذاء ملكات النحل": "Royal Jelly", "حبوب اللقاح": "Bee Pollen", "مشتقات النحل": "Bee Products",
    "عكبر": "Propolis", "كريم سم النحل": "Bee Venom Cream", "جنسنج": "Ginseng",
    "عسل حبة البركة السوداء": "Black Seed Honey", "عسل اليانسون": "Anise Honey",
    "عسل شوكة سمرة جنوبي": "Southern Samra Thorn Honey", "عسل الغابة السوداء": "Black Forest Honey",
    "عسل أبو فروة الكستناء": "Chestnut Honey", "عسل البردقوش": "Marjoram Honey",
    "عسل طلح جنوبي وحائلي": "Southern and Hail Talh Honey", "عسل الصبار المر": "Bitter Aloe Vera Honey",
    "عسل المجرى الأبيض": "White Majra Honey", "عسل زهور برية بلدي": "Local Wildflower Honey",
    "عسل زهور البرسيم": "Clover Flower Honey", "عسل المورينجا": "Moringa Honey",
    "عسل الأثل": "Athal (Tamarisk) Honey", "خلطة الجبال": "Aljebal Mountain Mix",
    "عروض اليوم الوطني 96": "Saudi National Day 96 Offers", "ملاعق عسل": "Honey Spoons",
    "تمر عجوة عالية المدينة": "Ajwa Alia Al-Madina Dates", "تمر سكري القصيم": "Qassim Sukkari Dates",
    "تلبينة نبوية": "Nabawi Talbinah", "سمن بلدي": "Local Ghee", "زبيب أحمر": "Red Raisins",
    "زبيب أسود": "Black Raisins", "مكسرات مشكلة": "Mixed Nuts", "لوز يمني": "Yemeni Almonds",
    "قهوة الشاذلية": "Shazliya Coffee", "العسل الاسباني": "Spanish Honey",
    "عسل مانوكا نيوزلندي": "New Zealand Manuka Honey", "تمر خلاص القصيم": "Qassim Khalas Dates",
    "عروض حصرية لمدة 48 ساعة": "48-Hour Exclusive Offers",
    "تمور": "Dates", "تين مجفف": "Dried Figs", "زيت سمسم": "Sesame Oil", "صمغ عربي": "Gum Arabic",
    "طلع النخل": "Date Palm Pollen", "عسل أكاسيا": "Acacia Honey", "عسل السلم": "Salam Honey",
}


def en_product_type(value):
    """يترجم نوع المنتج جزءًا جزءًا (الفاصل ‹>›). يعيد None إن بقي جزء بلا ترجمة."""
    parts = [" ".join(p.split()) for p in (value or "").split(">") if p.strip()]
    out = [p if not AR.search(p) else EN_PRODUCT_TYPE.get(p) for p in parts]
    return None if not out or None in out else " > ".join(out)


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
        json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)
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
        with open(SALLA_LOG, encoding="utf-8") as f:
            for line in f:
                if '"name"' not in line or f'"{store}"' not in line:
                    continue
                try:
                    r = json.loads(line)
                    if r.get("store") != store or r.get("lang") != lang or not r.get("ok") or "name" not in (r.get("fields") or []):
                        continue
                    info, at, pid = r.get("info") or {}, _utc(r["at"]), str(r["id"])
                    name = (info.get("name") or (info.get("new") or {}).get("name") or "").strip()
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if name and (pid not in out or out[pid][2] < at):
                    out[pid] = (name, None, at)
    except OSError:
        pass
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


def _arabic_share(text):
    letters = LETTER.findall(text or "")
    return (len(AR.findall(text or "")) / len(letters)) if letters else 0.0


URDU_ONLY = re.compile("[کگںھہۃیےٹڈڑ]")


def _same_text(a, b):
    """الأردية تكتب بالحرف العربي، فنص صفحة /ur الذي يطابق العربي (أو يكاد) لم يُترجم بعد (2026-10-06)."""
    import difflib
    # حروف خاصة بالأردية (ی ک گ ہ ے ں ٹ ڈ ڑ ھ ۃ) لا تكتبها عناوين سلة العربية. وجودها يعني أن المحرر كتب
    # الأردية، فالأسماء المنقولة صوتًا (مانوکا، جنسنگ، اکلیل الجبل) ترجمة لا نص عربي (P-1622، 2026-11-29)
    if URDU_ONLY.search(a or "") and not URDU_ONLY.search(b or ""):
        return False
    return difflib.SequenceMatcher(None, " ".join((a or "").split()), " ".join((b or "").split())).ratio() >= 0.6


PAREN_AR = re.compile(r"\s*[(（][^()（）]*[\u0600-\u06FF][^()（）]*[)）]")


def drop_arabic(desc, title):
    """كلمة عربية بين قوسين في وصف إنجليزي سليم تُحذف بقوسيها، والجملة التي يبقى فيها عربي تُحذف. كانت كلمة واحدة
    «nakhwa (نخوة)» تُخرج المنتج كله من ملفات الإنجليزية الثلاثة بحارس النقاء (هيالة 257201169، 2026-12-22)."""
    t = PAREN_AR.sub("", desc)
    t = " ".join(p for p in re.split(r"(?<=[.!?])\s+", t) if not AR.search(p)).strip()
    return t if len(t) >= 40 else title


def _season(text):
    return next((name for name, rx in EN_SEASONS if rx.search(text or "")), None)


def _season_ar(title):
    """موسم العنوان العربي. ملفا سناب وميتا بلا custom_label_1، فكان كل عرض موسمي يُحسب «دائمًا» ويُستبعد من ملفهما
    الإنجليزي: 14 من 38 في إنصاف، وفيها الأكثر مبيعًا (2026-12-22)."""
    return next((name for name, rx in AR_SEASONS if rx.search(title or "")), "دائم")


AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹०१२३४५६७८९", "0123456789" * 3)


EN_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
                   "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
EN_NUMBER_WORD_RE = re.compile(r"\b(" + "|".join(EN_NUMBER_WORDS) + r")\b", re.I)


def _numbers(text):
    return set(_number_list(text))


def _number_list(text):
    # العدد المكتوب بالكلمات في الإنجليزية (Three jars) يُعدّ رقمًا حتى لا يُستبعد المنتج خطأً
    text = EN_NUMBER_WORD_RE.sub(lambda m: EN_NUMBER_WORDS[m.group(1).lower()], text or "")
    # نسبة الخصم (37%) ترويج لا هوية منتج: عنوان الإنجليزية النظيف بلا خصم صحيح، فلا تُعدّ رقمًا ناقصًا
    text = re.sub(r"\d+(?:\.\d+)?\s*[%٪]", " ", text.translate(AR_DIGITS))
    text = re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", text)   # الفاصلة العشرية (5,5 في الإندونيسية والتركية والفرنسية) = 5.5
    return re.findall(r"\d+(?:\.\d+)?", text)


# عدد يُحسب مما بقي في الترجمة ليس ناقصًا. كان الفحص الحرفي يستبعد 44 ترجمة صحيحة في 8 لغات، منها أكثر العروض بيعًا (2026-12-22):
#   «12 عبوة × 1 جرام (المجموع 12 جرام)» ← «12 packs 12 g»، و«4 كيلو + 2 كيلو مجانا» ← «6 kg (3 × 2 kg)».
# ولا يُقبل إلا ما تثبته القسمة أو الجمع. وما لا يُحسب (سماكة 8 ملم، ورقم الدرجة) يبقى ناقصًا.
PACKS_AR = re.compile(r"(?:(\d+)\s*عبو(?:ة|ات)|عبوتين)[^×+(]*×\s*(\d+(?:\.\d+)?)\s*(?:جرام|غرام|كيلو)\s*\(المجموع\s*(\d+(?:\.\d+)?)")
FREE_AR = re.compile(r"(\d+(?:\.\d+)?)\s*كيلو[^+(]*\+\s*(\d+(?:\.\d+)?)\s*كيلو\s*مجان")
TWO_WORD = re.compile(r"\bdua\b|(?:^|\s)دو\s", re.I)     # «اثنان» في الإندونيسية والأردية


def _missing_numbers(ar_title, title):
    """أرقام العنوان العربي الغائبة عن الترجمة، بعد حذف ما يثبته الحساب."""
    have, ar = _number_list(title), (ar_title or "").translate(AR_DIGITS)
    miss = _numbers(ar_title) - set(have)
    m = PACKS_AR.search(ar) if miss else None
    if m:
        count, unit, total = m.group(1) or "2", m.group(2), m.group(3)
        if count == "2" and TWO_WORD.search(title):
            have = have + ["2"]
        # العدد والمجموع المتساويان (12 عبوة، 12 جرامًا) يُكتبان مرتين، وإلا فأحدهما خاطئ أو غائب
        if min(have.count(count), have.count(total)) >= (2 if count == total else 1) and float(count) * float(unit) == float(total) \
                and unit not in _numbers(ar[:m.start(2)] + " " + ar[m.end(2):]):
            miss = miss - {unit}
    m = FREE_AR.search(ar) if miss else None
    if m:
        paid, free = m.groups()
        if {"%g" % (float(paid) + float(free)), free} <= set(have) \
                and paid not in _numbers(ar[:m.start(1)] + " " + ar[m.end(1):]):
            miss = miss - {paid}
    return miss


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


def _script_ok(lang_script, text):
    """النص مكتوب بنظام اللغة المطلوبة (لا عربي في لغة لاتينية، ولا لاتيني خالص في الهندية والصينية)."""
    if lang_script == "latin":
        return _arabic_share(text) <= 0.05
    letters = re.findall(r"[^\W\d_]", text or "")
    own = len(SCRIPT_RE[lang_script].findall(text or ""))
    if letters and own / len(letters) >= 0.3:
        return True
    # الصينية تكتب الكلمة بحرف أو حرفين، فاسما «Majra» و«Mardisia» يغلبان عنوانًا صينيًّا صحيحًا: الكلمة اللاتينية تُعدّ واحدة (2026-12-22)
    return lang_script == "cjk" and own > len(re.findall(r"[A-Za-zÀ-ɏ]+", text or ""))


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
