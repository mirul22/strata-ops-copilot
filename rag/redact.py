import re

# Malaysian IC: YYMMDD-PB-#### with or without dashes.
IC = re.compile(r"(?<!\d)\d{6}-?\d{2}-?\d{4}(?!\d)")
# Mobile (01X) and landline (0X) numbers, with +60 or 0, spaces or dashes.
PHONE = re.compile(r"(?<![\d+])(?:\+?60|0)1?\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)")


def redact_counted(text: str) -> tuple[str, int, int]:
    """Mask IC numbers before phones, so a 12-digit IC is not read as a phone.
    Returns the text and how many IC and phone numbers were masked."""
    text, ics = IC.subn("[IC]", text)
    text, phones = PHONE.subn("[PHONE]", text)
    return text, ics, phones


def redact(text: str) -> str:
    return redact_counted(text)[0]
