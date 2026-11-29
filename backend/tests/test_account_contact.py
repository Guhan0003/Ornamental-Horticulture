import pytest

from app.services.accounts.contact import normalize_email, normalize_indian_phone


def test_emails_are_trimmed_and_lowercased():
    assert normalize_email("  Asha@Example.COM ") == "asha@example.com"


@pytest.mark.parametrize(
    "typed",
    ["9876543210", "98765 43210", "09876543210", "919876543210", "+91 98765-43210", "+91(98765)43210"],
)
def test_the_ways_an_indian_mobile_is_typed_are_one_number(typed):
    assert normalize_indian_phone(typed) == "+919876543210"


@pytest.mark.parametrize(
    "typed", ["", "12345", "5876543210", "+1 415 555 0100", "044 2345 6789", "98765432101", "abcdefghij"]
)
def test_anything_else_is_refused(typed):
    assert normalize_indian_phone(typed) is None
