"""Hide payment secrets a guest types in the chat, before the message is saved or sent to Gemini.

The agent never needs them (it cannot take payments), and card security codes must never be stored.

    "Card 4111 1111 1111 1111, CVV 123"  ->  "Card [card number removed], CVV [removed]"
"""

import re

# 13 to 19 digits, optionally split by single spaces or dashes (how card numbers are typed).
CARD_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
# A short code right after a word that names it: "CVV 123", "OTP is 482913", "UPI PIN: 4321".
SECRET_CODE = re.compile(
    r"\b(cvv2?|cvc2?|security code|otp|one[- ]time (?:password|code)|verification code|pin(?!\s?code))\b"
    r"(\D{0,15}?)\d{3,8}(?!\d)",
    re.IGNORECASE,
)


def mask_payment_details(text: str) -> str:
    text = CARD_NUMBER.sub(_mask_card_number, text)
    return SECRET_CODE.sub(lambda m: f"{m[1]}{m[2]}[removed]", text)


def _mask_card_number(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match[0])
    return "[card number removed]" if _passes_luhn_check(digits) else match[0]


def _passes_luhn_check(digits: str) -> bool:
    """Every real card number passes this checksum; most other long numbers don't."""
    total = 0
    for position, digit in enumerate(int(d) for d in reversed(digits)):
        if position % 2:
            digit = digit * 2 - 9 if digit > 4 else digit * 2
        total += digit
    return total % 10 == 0
