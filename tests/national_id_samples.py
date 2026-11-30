"""Synthetic national-ID fixtures. No issued identifiers or production helpers are used."""


def _luhn_check_digit(payload: str) -> str:
    # Walk from the check-digit end; the last digit of the payload has weight 2
    # for either payload length. Add the decimal digits of each product.
    subtotal = sum(
        int(digit)
        for i, value in enumerate(reversed(payload))
        for digit in str(int(value) * (2 if i % 2 == 0 else 1))
    )
    return str(-subtotal % 10)


def saudi_id(prefix: str = "1", serial: str = "04820637") -> str:
    payload = prefix + serial
    return payload + _luhn_check_digit(payload)


def emirates_id(year: int = 1996, serial: str = "0462081", prefix: str = "784") -> str:
    payload = f"{prefix}{year:04d}{serial}"
    return payload + _luhn_check_digit(payload)


def egyptian_id(
    century: str = "3", yymmdd: str = "000229", governorate: str = "01", serial: str = "0007"
) -> str:
    # Raw components deliberately allow tests to construct invalid calendar dates.
    payload = century + yymmdd + governorate + serial
    # Fixture convention only: Luhn gives each invented payload a repeatable
    # decimal suffix. It is NOT the Egyptian issuer's checksum algorithm.
    return payload + _luhn_check_digit(payload)
