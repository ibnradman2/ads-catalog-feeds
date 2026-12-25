# -*- coding: utf-8 -*-
"""فحوص ترجمة العنوان: نظام الكتابة، والخلط بالإنجليزية، والموسم، والأرقام الغائبة (فُصلت من feed_english.py، 2026-12-25)."""
import difflib
import re

from fe_text import AR, clean_title
from fp_enrich import SEASONS as AR_SEASONS

SCRIPT_RE = {"latin": re.compile(r"[A-Za-zÀ-ɏ]"), "arabic": re.compile(r"[؀-ۿ]"),
             "devanagari": re.compile(r"[ऀ-ॿ]"), "cjk": re.compile(r"[一-鿿]")}
LETTER = re.compile(r"[A-Za-z\u0600-\u06FF]")
# المواسم بالإنجليزية، بأسماء تسمية custom_label_1 العربية في catalog_feed_proxy.SEASONS
EN_SEASONS = [("اليوم الوطني", re.compile(r"national\s+day", re.I)),
              ("يوم التأسيس", re.compile(r"found(?:ation|ing)\s+day", re.I)),
              ("رمضان", re.compile(r"ramadan", re.I)),
              ("العيد", re.compile(r"\beid\b", re.I)),
              ("الشتاء", re.compile(r"winter", re.I))]
MIXED_EN = re.compile(r"\b(the|with|and|of|for|honey|jar|jars|natural|pure|box|bottle|delivery|free|offer|gift)\b", re.I)
# كلمات من القائمة هي كلمات صحيحة في لغتها أو مستعارة فيها، فلا تُعدّ خلطًا (قياس 2026-12-22 على الملفات الحية: كانت
# تستبعد 147 عنوانًا فلبينيًّا و58 إسبانيًّا سليمًا لو عمل حد الكلمة بلا هذا الاستثناء، P-3824)
MIXED_OK = {"tl": {"natural", "honey", "box", "gift"}, "es": {"natural", "box"}, "id": {"box"}}
BRAND_PHRASES = re.compile(r"Honey Bros|Premium Manuka Honey|Manuka Honey|Black Seed Honey", re.I)


def _mixed_en(lang, title):
    """عدد الكلمات الإنجليزية الدخيلة في العنوان كما سيُنشر، بعد حذف عبارة العرض منه (وإلا استبعد «Free Delivery» منتجًا سليمًا، 2026-12-22)."""
    return sum(w.lower() not in MIXED_OK.get(lang, ()) for w in MIXED_EN.findall(BRAND_PHRASES.sub(" ", clean_title(title, lang))))


def _arabic_share(text):
    letters = LETTER.findall(text or "")
    return (len(AR.findall(text or "")) / len(letters)) if letters else 0.0


URDU_ONLY = re.compile("[کگںھہۃیےٹڈڑ]")


def _same_text(a, b):
    """الأردية تكتب بالحرف العربي، فنص صفحة /ur الذي يطابق العربي (أو يكاد) لم يُترجم بعد (2026-10-06)."""
    # حروف خاصة بالأردية (ی ک گ ہ ے ں ٹ ڈ ڑ ھ ۃ) لا تكتبها عناوين سلة العربية. وجودها يعني أن المحرر كتب
    # الأردية، فالأسماء المنقولة صوتًا (مانوکا، جنسنگ، اکلیل الجبل) ترجمة لا نص عربي (P-1622، 2026-11-29)
    if URDU_ONLY.search(a or "") and not URDU_ONLY.search(b or ""):
        return False
    return difflib.SequenceMatcher(None, " ".join((a or "").split()), " ".join((b or "").split())).ratio() >= 0.6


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
