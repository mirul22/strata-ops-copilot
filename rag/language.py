import re
from typing import Literal

Language = Literal["english", "malay"]

# Common words only, with chat short forms. Words that are the same in both
# languages, such as "deposit", and building names are left out.
MALAY_WORDS = """
ada adalah akan apa apakah atau awak bagi bagaimana bahawa bawah bayar belum
berapa berapakah bila bilakah blh boleh bolehkah brp buat bukan buka dah dalam
dan dapat dari daripada dekat dengan dgn di dia dibenarkan dkt dorg dr hari
hingga ialah ini itu jadi jangan je jika juga kalau kami kat ke kena kepada
kita kpd lagi macam malam mana masa mau mcm mesti mula mlm nak nk oleh org
pada pagi perlu petang pkl pkul pukul punya sahaja sampai sebelum sebulan
selepas sila smpai sudah supaya sy saya tak tau tahu tdk telah tengah
tentang tetapi tidak tolong tu tnya tanya tutup dibuka ditutup untuk utk
ya yang yg
"""
ENGLISH_WORDS = """
a about after an and any are as at be been before but by can could did do does
every for from had has have how i if in is it its me must my need no not of on
or our please should so that the their there they this to until was we were
what when where which who will with would you your
"""
MALAY = set(MALAY_WORDS.split())
ENGLISH = set(ENGLISH_WORDS.split())


def language(text: str) -> Language | None:
    """Malay when it has at least as many common Malay words as English ones, so a
    mixed question gets a Malay answer. None when it has neither."""
    words = re.findall(r"[a-z]+(?:-[a-z]+)*", text.lower())
    malay = sum(w in MALAY for w in words)
    english = sum(w in ENGLISH for w in words)
    if not malay and not english:
        return None
    return "malay" if malay >= english else "english"


def is_plain_english(text: str) -> bool:
    """False for any doubt: one common Malay word, a Chinese character, or no common
    English word. A needless translation costs a second, a missed one the answer."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    foreign = any(c.isalpha() and not c.isascii() for c in text)
    return bool(words & ENGLISH) and not words & MALAY and not foreign
