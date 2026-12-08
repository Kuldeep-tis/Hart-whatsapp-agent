import pytest

from core.privacy import mask_payment_details


@pytest.mark.parametrize("text, expected", [
    ("Card 4111 1111 1111 1111, CVV 123", "Card [card number removed], CVV [removed]"),
    ("card 5555-5555-5555-4444 cvc: 987", "card [card number removed] cvc: [removed]"),
    ("My OTP is 482913", "My OTP is [removed]"),
    ("one-time password 123456", "one-time password [removed]"),
    ("UPI PIN 4321", "UPI PIN [removed]"),
])
def test_payment_secrets_are_hidden(text, expected):
    assert mask_payment_details(text) == expected


@pytest.mark.parametrize("text", [
    "Call +91 98765 43210 or 0141-2345678",   # phone numbers
    "Our pin code is 302001",                  # an Indian postal code, not a PIN
    "From 2026-12-20 to 2026-12-22, 2 adults",
    "Prices are 6000 - 7500 a night",
    "Booking ref 1234567890123",              # 13 digits, but not a valid card number
])
def test_other_numbers_are_kept(text):
    assert mask_payment_details(text) == text
