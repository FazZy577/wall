"""ROB-2: contact data is redacted from seller text before it is stored or shown.

Rules (documented in docs/ESTADO_PROYECTO.md):
- Phone: a Spanish number of exactly 9 digits that starts with 6, 7, 8 or 9, written
  together or in the usual groups 3-3-3, 3-2-2-2 or 2-3-2-2 with single spaces, dots
  or dashes, optionally after +34 or 0034. It must not touch another digit (directly or
  across one separator), so prices, years, codes, ids and EAN barcodes stay intact.
- E-mail: local@domain.tld.
- Messaging: wa.me/..., t.me/... and telegram.me/... links (with or without https://
  and www.), and @handles of 3 or more characters that are not part of an e-mail.
Analysis may still use the original text in memory; only what is persisted or shown
goes through redact_contact_data.
"""

import re
from typing import Final

PHONE_MARK: Final = "[TELEFONO]"
EMAIL_MARK: Final = "[EMAIL]"
CONTACT_MARK: Final = "[CONTACTO]"

_SEP = r"[ .\-]?"
_PHONE: Final = re.compile(
    r"(?<!\d)(?<!\d[ .\-])"  # no digit right before, nor across one separator
    r"(?:(?:\+|00)34" + _SEP + r")?"
    r"(?:"
    r"[6-9]\d{2}" + _SEP + r"\d{3}" + _SEP + r"\d{3}"  # 612 345 678
    r"|[6-9]\d{2}" + _SEP + r"\d{2}" + _SEP + r"\d{2}" + _SEP + r"\d{2}"  # 612 34 56 78
    r"|[6-9]\d" + _SEP + r"\d{3}" + _SEP + r"\d{2}" + _SEP + r"\d{2}"  # 91 123 45 67
    r")"
    r"(?![ .\-]?\d)"  # no digit right after, nor across one separator
)
_EMAIL: Final = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}")
_MESSAGING_LINK: Final = re.compile(
    r"(?:https?://)?(?:www\.)?(?:wa\.me|t\.me|telegram\.me)/[\w\-+]+", re.IGNORECASE
)
_HANDLE: Final = re.compile(r"(?<![\w@.])@[A-Za-z0-9_](?:[A-Za-z0-9_.]*[A-Za-z0-9_])?")


def _handle(match: re.Match[str]) -> str:
    return CONTACT_MARK if len(match.group(0)) >= 4 else match.group(0)  # "@" + 3 chars


def redact_contact_data(text: str) -> str:
    """Replace phones, e-mails and messaging contacts with the agreed markers."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    text = _EMAIL.sub(EMAIL_MARK, text)
    text = _MESSAGING_LINK.sub(CONTACT_MARK, text)
    text = _PHONE.sub(PHONE_MARK, text)
    return _HANDLE.sub(_handle, text)
