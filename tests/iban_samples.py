"""Synthetic IBAN fixtures computed independently by ISO 13616 MOD 97-10.

No issued account numbers, real bank identifiers, or production helpers from
``django_rtl_admin.ibans`` are used here.
"""

from __future__ import annotations

# Verified SWIFT ISO 13616 IBAN Registry country lengths and synthetic BBAN
# seeds (using placeholder "XXXX" where a national BBAN starts with 4!a, and
# zero-padded synthetic test sequences elsewhere).
SYNTHETIC_BBANS: dict[str, str] = {
    "SA": "00" + "0" * 14 + "0102",  # 20 -> total 24
    "AE": "000" + "0" * 12 + "0102",  # 19 -> total 23
    "EG": "00000000" + "0" * 13 + "0102",  # 25 -> total 29
    "JO": "XXXX" + "0000" + "0" * 14 + "0102",  # 26 -> total 30
    "KW": "XXXX" + "0" * 18 + "0102",  # 26 -> total 30
    "BH": "XXXX" + "0" * 10 + "0102",  # 18 -> total 22
    "QA": "XXXX" + "0" * 17 + "0102",  # 25 -> total 29
    "LB": "0000" + "0" * 16 + "0102",  # 24 -> total 28
    "IQ": "XXXX" + "000" + "0" * 8 + "0102",  # 19 -> total 23
    "TN": "00000" + "0" * 11 + "0102",  # 20 -> total 24
    "LY": "000000" + "0" * 11 + "0102",  # 21 -> total 25
    "MR": "0000000000" + "0" * 9 + "0102",  # 23 -> total 27
    "SD": "00" + "0" * 8 + "0102",  # 14 -> total 18
    "PS": "XXXX" + "0" * 17 + "0102",  # 25 -> total 29
}


def compute_check_digits(country: str, bban: str) -> str:
    """Compute two-digit ISO 13616 check digits for ``country`` + ``bban``."""
    code = country.upper()
    body = bban.upper()
    rearranged = body + code + "00"
    expanded = "".join(str(ord(ch) - 55) if "A" <= ch <= "Z" else ch for ch in rearranged)
    check = 98 - (int(expanded) % 97)
    return f"{check:02d}"


def synthetic_iban(country: str = "SA", bban: str | None = None) -> str:
    """Build a synthetic valid compact IBAN for ``country``."""
    code = country.upper()
    resolved_bban = (SYNTHETIC_BBANS[code] if bban is None else bban).upper()
    return f"{code}{compute_check_digits(code, resolved_bban)}{resolved_bban}"
