"""
The email that carries a one-time code, and the one sent instead to an email with
no account: subject, plain text and HTML.
"""

import re

import pytest

from app.services.accounts.otp_email import (
    LIVE_SITE_URL,
    build_code_email,
    build_no_account_email,
    public_site_url,
)

CODE = "702185"
SITE = "https://www.stomatalworld.app"


def email(purpose="sign_in", minutes=10, site=SITE, code=CODE, production=True):
    return build_code_email(code, purpose, minutes, site, production=production)


def no_account(purpose="sign_in", site=SITE, production=True):
    return build_no_account_email(purpose, site, production=production)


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
def test_in_production_a_development_address_never_reaches_a_customer(configured):
    assert public_site_url(configured, production=True) == LIVE_SITE_URL
    for sent in (email(site=configured), no_account(site=configured)):
        for body in (sent.text, sent.html):
            assert "localhost" not in body and "127.0.0.1" not in body and "[::1]" not in body
            assert LIVE_SITE_URL in body


@pytest.mark.parametrize(
    ("configured", "used"),
    [
        ("http://localhost:5173/", "http://localhost:5173"),
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
        ("http://[::1]:5173", "http://[::1]:5173"),
    ],
)
def test_in_development_a_local_address_is_used_as_given(configured, used):
    # So the owner can follow the links on the machine that sent them.
    assert public_site_url(configured, production=False) == used
    assert f'href="{used}"' in email(site=configured, production=False).html
    assert f"{used}/login?mode=signup" in no_account(site=configured, production=False).text


@pytest.mark.parametrize("configured", ["", "not a url", "ftp://example.com"])
def test_anything_but_a_web_address_gives_way_to_the_live_shop_everywhere(configured):
    assert public_site_url(configured, production=False) == LIVE_SITE_URL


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


# ---------------------------------------------------------------- no account


@pytest.mark.parametrize(
    ("purpose", "asked"),
    [
        ("sign_in", "asked to sign in to StomatalWorld with this email"),
        (
            "reset_password",
            "asked to reset the password for a StomatalWorld account with this email",
        ),
    ],
)
def test_the_no_account_email_says_so_for_its_purpose(purpose, asked):
    sent = no_account(purpose)
    assert sent.subject == "No StomatalWorld account for this email"
    assert sent.text.splitlines()[0] == "No account with this email"
    assert f"{asked}, but there's no account for it." in sent.text
    assert f"{asked}, but there&#x27;s no account for it." in sent.html
    assert ">No account with this email</h1>" in sent.html
    assert "<title>No account with this email | StomatalWorld</title>" in sent.html


def test_the_no_account_email_points_to_signing_up_and_signing_in():
    sent = no_account()
    assert f"Create an account: {SITE}/login?mode=signup\n" in sent.text
    assert f"Sign in another way: {SITE}/login\n" in sent.text
    # The button first, then the plain link, then the shop in the footer.
    assert re.findall(r'href="([^"]+)"', sent.html) == [
        f"{SITE}/login?mode=signup",
        f"{SITE}/login",
        SITE,
    ]
    assert ">Create an account</a>" in sent.html
    assert ">Sign in another way</a>" in sent.html


def test_the_no_account_email_carries_no_code():
    sent = no_account()
    assert not re.search(r"\d{6}", sent.subject + sent.text)
    assert 'class="sw-box sw-code"' not in sent.html
    assert "If you didn't ask for this, you can ignore this email." in sent.text
    assert "If you didn&#x27;t ask for this, you can ignore this email." in sent.html


def test_the_no_account_email_is_safe_for_email_clients():
    html = no_account().html
    assert "<script" not in html.lower() and "<img" not in html.lower()
    assert "@import" not in html and "url(" not in html
    tables = re.findall(r"<table\b[^>]*>", html)
    assert tables and all('role="presentation"' in table for table in tables)
