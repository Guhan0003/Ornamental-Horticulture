"""The email that carries a one-time code: subject, plain text and HTML."""

import re

import pytest

from app.services.accounts.otp_email import LIVE_SITE_URL, build_code_email, public_site_url

CODE = "702185"
SITE = "https://www.stomatalworld.app"


def email(purpose="sign_in", minutes=10, site=SITE, code=CODE):
    return build_code_email(code, purpose, minutes, site)


@pytest.mark.parametrize(
    ("purpose", "subject", "first_line"),
    [
        (
            "sign_in",
            f"{CODE} is your StomatalWorld code",
            f"Your StomatalWorld sign-in code is: {CODE}",
        ),
        (
            "verify_email",
            f"{CODE} is your StomatalWorld confirmation code",
            f"Your StomatalWorld confirmation code is: {CODE}",
        ),
        (
            "sign_up",
            f"{CODE} is your StomatalWorld confirmation code",
            f"Your StomatalWorld confirmation code is: {CODE}",
        ),
        (
            "reset_password",
            f"{CODE} is your StomatalWorld password reset code",
            f"Your StomatalWorld password reset code is: {CODE}",
        ),
    ],
)
def test_the_code_leads_the_subject_and_the_text(purpose, subject, first_line):
    # Where Gmail's "Copy code" button and iPhone's code autofill look for it.
    sent = email(purpose)
    assert sent.subject == subject
    assert sent.text.splitlines()[0] == first_line


@pytest.mark.parametrize(
    ("purpose", "heading"),
    [
        ("sign_in", "Your sign-in code"),
        ("verify_email", "Confirm your email"),
        ("reset_password", "Reset your password"),
    ],
)
def test_the_html_has_the_heading_for_its_purpose(purpose, heading):
    html = email(purpose).html
    assert f">{heading}</h1>" in html
    assert f"<title>{heading} | StomatalWorld</title>" in html


def test_the_html_code_is_one_unbroken_run_of_digits():
    # A double-tap or a copy should pick up the code and nothing else, so it is
    # spaced with letter-spacing, never with spaces or a cell per digit.
    html = email().html
    assert re.search(rf">{CODE}</td>", html)
    body = html.split("</div>", 1)[1]  # past the preview text, which has it too
    assert body.count(CODE) == 1


@pytest.mark.parametrize(("minutes", "wording"), [(10, "10 minutes"), (1, "1 minute.")])
def test_both_bodies_say_how_long_the_code_works(minutes, wording):
    sent = email(minutes=minutes)
    assert f"It works for {wording}" in sent.text
    assert f"It works for {wording}" in sent.html


def test_both_bodies_say_what_to_do_if_unexpected():
    sent = email()
    line = "If you didn't ask for this, you can ignore this email."
    assert line in sent.text
    assert line.replace("'", "&#x27;") in sent.html


def test_the_preview_text_carries_the_code_and_is_hidden():
    html = email().html
    preheader = re.search(r'<div style="display:none;[^"]*">([^<]*)', html)
    assert preheader is not None
    assert "max-height:0" in preheader.group(0) and "opacity:0" in preheader.group(0)
    assert preheader.group(1).startswith(f"{CODE} is your code. It works for 10 minutes.")


def test_the_html_is_safe_for_email_clients():
    html = email().html
    assert "<script" not in html.lower()
    assert "<img" not in html.lower()
    assert "@import" not in html and "url(" not in html
    assert "fonts.googleapis" not in html
    # The only web address in it is the shop's own link in the footer.
    assert re.findall(r"https?://[^\s\"'<>]+", html) == [SITE]
    assert '<html lang="en">' in html
    assert 'name="color-scheme" content="light dark"' in html
    assert 'name="supported-color-schemes" content="light dark"' in html
    tables = re.findall(r"<table\b[^>]*>", html)
    assert tables and all('role="presentation"' in table for table in tables)


@pytest.mark.parametrize(
    "configured",
    ["http://localhost:5173", "http://127.0.0.1:8000/", "http://[::1]:5173", "", "not a url"],
)
def test_a_development_address_never_reaches_a_customer(configured):
    sent = email(site=configured)
    assert public_site_url(configured) == LIVE_SITE_URL
    for body in (sent.text, sent.html):
        assert "localhost" not in body and "127.0.0.1" not in body and "[::1]" not in body
        assert LIVE_SITE_URL in body


def test_a_real_site_address_is_used_as_given():
    assert public_site_url("https://staging.stomatalworld.app/") == (
        "https://staging.stomatalworld.app"
    )
    assert 'href="https://staging.stomatalworld.app"' in email(
        site="https://staging.stomatalworld.app"
    ).html


def test_whatever_goes_into_the_html_is_escaped():
    html = email(code="<b>1</b>").html
    assert "<b>1</b>" not in html
    assert "&lt;b&gt;1&lt;/b&gt;" in html
