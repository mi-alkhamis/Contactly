import re
import unicodedata
from datetime import UTC
from zoneinfo import ZoneInfo

import jdatetime

DIGITS = "۰۱۲۳۴۵۶۷۸۹"
TRANS = str.maketrans("يك" + DIGITS + "٠١٢٣٤٥٦٧٨٩", "یک" + "0123456789" * 2)
ALPHABET = "اآأإبپتثجچحخدذرزژسشصضطظعغفقکگلمنوهی"
SORT = str.maketrans({c: chr(0x100 + i) for i, c in enumerate(ALPHABET)})


def fa(value):
    return str(value).translate(str.maketrans("0123456789", DIGITS))


def jalali(value):
    local = value.replace(tzinfo=UTC).astimezone(ZoneInfo("Asia/Tehran"))
    return fa(
        jdatetime.datetime.fromgregorian(datetime=local).strftime("%Y/%m/%d  %H:%M")
    )


def canonical(s):
    return " ".join(unicodedata.normalize("NFC", s or "").translate(TRANS).split())


def norm(s):
    s = canonical(s).casefold()
    return "".join(
        c for c in s if unicodedata.category(c) != "Mn" and c not in "ـ\u200c\u200d "
    )


def sort_key(s):
    return norm(s).translate(SORT)


def extension(s):
    return re.sub(r"[\s().-]", "", canonical(s))
