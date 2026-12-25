# -*- coding: utf-8 -*-
"""أسماء ملفات اللغات: العلامة بحروف كل لغة، ونوع المنتج بالإنجليزية (فُصلت من feed_english.py، 2026-12-25)."""
from fe_text import AR

# العلامة الإنجليزية الموحدة بدل القيم العربية الثلاث (قرار المالك 2026-09-28، البند P-merchant-011)
EN_BRAND = {"asal": "Asal Aljebal", "areesh": "Areesh", "hayala": "Hayala", "insaf": "Insaf"}
# علامة المتجر بحروف لغة الملف حين تكون غير لاتينية (أمر المالك 2026-10-11: لا بيانات بغير لغة الملف)
BRAND_L = {"ur": {"asal": "عسل الجبل", "areesh": "عریش", "hayala": "ہیالہ", "insaf": "انصاف"},
           "hi": {"asal": "असल अल-जबल", "areesh": "अरीश", "hayala": "हयाला", "insaf": "इंसाफ़"},
           "zh": {"asal": "阿萨尔·阿尔杰巴勒", "areesh": "阿里什", "hayala": "哈亚拉", "insaf": "Insaf"}}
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
