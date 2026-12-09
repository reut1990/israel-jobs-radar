"""Decide whether a job is in Israel, and which Israeli city it is in.

Sources spell places many ways ("Tel Aviv-Yafo", "TLV", "תל אביב-יפו", "Tel-Aviv,
Israel"), so every city is mapped to one canonical English name. The canonical city
is used for display and for the duplicate-detection key.
"""
from __future__ import annotations

import re

# canonical city -> spellings (lower case, English and Hebrew)
CITY_ALIASES: dict[str, list[str]] = {
    "Tel Aviv": ["tel aviv", "tel-aviv", "telaviv", "tel aviv-yafo", "tel aviv yafo", "tel aviv-jaffa",
                 "tlv", "jaffa", "yafo", "תל אביב", "תל אביב-יפו", "תל-אביב", "יפו"],
    "Herzliya": ["herzliya", "herzlia", "herzelia", "herzliyya", "herzliya pituach", "הרצליה", "הרצליה פיתוח"],
    "Haifa": ["haifa", "matam", "חיפה", "מת\"ם"],
    "Jerusalem": ["jerusalem", "ירושלים"],
    "Petah Tikva": ["petah tikva", "petach tikva", "petah tiqva", "petah-tikva", "petach-tikva", "petah tikvah",
                    "petach tikvah", "פתח תקווה", "פתח תקוה", "פ\"ת"],
    "Ramat Gan": ["ramat gan", "ramat-gan", "רמת גן"],
    "Bnei Brak": ["bnei brak", "bnei-brak", "bney brak", "בני ברק"],
    "Givatayim": ["givatayim", "givataim", "גבעתיים"],
    "Ra'anana": ["ra'anana", "raanana", "ra’anana", "רעננה"],
    "Netanya": ["netanya", "natanya", "נתניה"],
    "Yokneam": ["yokneam", "yoqneam", "yokneam illit", "yokneam ilit", "yoqneam illit", "יקנעם", "יקנעם עילית",
                "יוקנעם", "יוקנעם עילית"],
    "Rehovot": ["rehovot", "רחובות"],
    "Ness Ziona": ["ness ziona", "nes ziona", "נס ציונה"],
    "Rishon LeZion": ["rishon lezion", "rishon le zion", "rishon letzion", "ראשון לציון"],
    "Hod HaSharon": ["hod hasharon", "hod ha'sharon", "hod-hasharon", "הוד השרון"],
    "Kfar Saba": ["kfar saba", "kfar-saba", "kefar sava", "כפר סבא"],
    "Ramat HaSharon": ["ramat hasharon", "ramat ha'sharon", "רמת השרון"],
    "Rosh HaAyin": ["rosh haayin", "rosh ha'ayin", "rosh ha-ayin", "rosh haain", "ראש העין"],
    "Airport City": ["airport city", "kiryat sde hateufa", "קריית שדה התעופה", "קרית שדה התעופה"],
    "Lod": ["lod", "לוד"],
    "Or Yehuda": ["or yehuda", "אור יהודה"],
    "Holon": ["holon", "חולון"],
    "Bat Yam": ["bat yam", "בת ים"],
    "Kiryat Ono": ["kiryat ono", "קרית אונו", "קריית אונו"],
    "Modi'in": ["modiin", "modi'in", "modi’in", "מודיעין", "מודיעין-מכבים-רעות"],
    "Be'er Sheva": ["beer sheva", "be'er sheva", "beersheba", "be'er-sheva", "באר שבע"],
    "Ashdod": ["ashdod", "אשדוד"],
    "Ashkelon": ["ashkelon", "אשקלון"],
    "Kiryat Gat": ["kiryat gat", "qiryat gat", "קרית גת", "קריית גת"],
    "Migdal HaEmek": ["migdal haemek", "migdal ha'emek", "migdal ha-emek", "מגדל העמק"],
    "Caesarea": ["caesarea", "קיסריה"],
    "Tirat Carmel": ["tirat carmel", "tirat hacarmel", "טירת כרמל"],
    "Yavne": ["yavne", "yavneh", "יבנה"],
    "Karmiel": ["karmiel", "carmiel", "כרמיאל"],
    "Nazareth": ["nazareth", "nazrat illit", "nof hagalil", "נצרת", "נוף הגליל"],
    "Kiryat Shmona": ["kiryat shmona", "קרית שמונה", "קריית שמונה"],
    "Glilot": ["glilot", "גלילות", "מתחם גלילות"],
    "Tzur Yigal": ["tzur yigal", "צור יגאל"],
    "Kadima-Tzoran": ["kadima", "tzoran", "קדימה צורן", "קדימה-צורן"],
    "Binyamina": ["binyamina", "בנימינה", "בנימינה גבעת עדה"],
    "Shoham": ["shoham", "שוהם"],
    "Yehud": ["yehud", "יהוד"],
    "Nesher": ["nesher", "נשר"],
    "Sderot": ["sderot", "שדרות"],
    "Dimona": ["dimona", "דימונה"],
    "Arad": ["arad", "ערד"],
    "Eilat": ["eilat", "אילת"],
    "Afula": ["afula", "עפולה"],
    "Hadera": ["hadera", "חדרה"],
    "Ariel": ["ariel", "אריאל"],
    "Kiryat Ata": ["kiryat ata", "קרית אתא"],
    "Kiryat Bialik": ["kiryat bialik", "קרית ביאליק"],
    "Even Yehuda": ["even yehuda", "אבן יהודה"],
    "Zichron Yaakov": ["zichron yaakov", "zikhron ya'akov", "זכרון יעקב"],
    "Ma'alot-Tarshiha": ["maalot", "ma'alot", "מעלות"],
    "Mevaseret Zion": ["mevaseret", "מבשרת ציון"],
    "Beit Shemesh": ["beit shemesh", "בית שמש"],
}

# Longer spellings first, so "tel aviv-yafo" wins over "yafo" and "kiryat gat" over "gat".
_ALIASES = sorted(((a, c) for c, al in CITY_ALIASES.items() for a in al), key=lambda x: -len(x[0]))
_CITY_RE = re.compile(
    "|".join(r"(?<![\w֐-׿])" + re.escape(a) + r"(?![\w֐-׿])" for a, _ in _ALIASES),
    re.I,
)
_CITY_BY_ALIAS = {a: c for a, c in _ALIASES}

ISRAEL_RE = re.compile(r"\bisrael\b|ישראל", re.I)
# Things that look like an Israeli city but are not (Arad, Ariel and Lod are also
# words or names elsewhere), checked only when the text has no "Israel" in it.
_AMBIGUOUS = {"Arad", "Ariel", "Lod", "Nesher", "Kadima-Tzoran", "Glilot", "Afula"}
_FOREIGN_RE = re.compile(r"\b(romania|usa|united states|india|brazil|argentina|spain|uk|germany)\b", re.I)


def israeli_city(text: str) -> str:
    """Canonical Israeli city named in `text`, or "Israel" if only the country is named, or ""."""
    if not text:
        return ""
    has_country = bool(ISRAEL_RE.search(text))
    for m in _CITY_RE.finditer(text):
        city = _CITY_BY_ALIAS[m.group(0).lower()]
        if city in _AMBIGUOUS and not has_country and (_FOREIGN_RE.search(text) or len(text) > 40):
            continue
        return city
    return "Israel" if has_country else ""


def is_israel(text: str) -> bool:
    return bool(israeli_city(text))
