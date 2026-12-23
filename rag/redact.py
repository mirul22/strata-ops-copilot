import re

# Malaysian IC: YYMMDD-PB-#### with dashes, two spaces or neither. One space is not
# enough, or "card 123456 900101-14-5678" would keep the end of the IC.
# "+601112345678" has 12 digits too but is a mobile number, so PHONE masks it.
IC = re.compile(r"(?<!\d)(?!(?<=\+)601\d{9})\d{6}(?:-?\d{2}-?| \d{2} )\d{4}(?!\d)")
# Mobile (01X) and landline (0X, or 08X with six digits in Sabah and Sarawak) numbers,
# with +60, 60 or 0, spaces or dashes. Six digits that start with 0 do not count, or
# "bay 085 012-345 6789" would keep the end of the phone number.
PHONE = re.compile(
    r"(?<!\d)(?:\+?60[- ]?|0)"
    r"(?:8\d[- ]?[1-9]\d{2}[- ]?\d{3}|1?\d[- ]?\d{3,4}[- ]?\d{4})(?!\d)"
)


def redact_counted(text: str) -> tuple[str, int, int]:
    """Mask IC numbers before phones, so a 12-digit IC is not read as a phone.
    Returns the text and how many IC and phone numbers were masked."""
    text, ics = IC.subn("[IC]", text)
    text, phones = PHONE.subn("[PHONE]", text)
    return text, ics, phones


def redact(text: str) -> str:
    return redact_counted(text)[0]
