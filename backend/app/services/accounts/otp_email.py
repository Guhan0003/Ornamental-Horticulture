"""
The emails sent when a code is asked for: the one that carries the code, and the
one sent instead to an email with no account behind it. Each has a subject, plain
text and HTML.

The code goes in the subject and on the first line of the text, which is where
Gmail's "Copy code" button and iPhone's code autofill look for it. The HTML is
built for email clients rather than browsers: tables for layout, styles inline,
no images, scripts or remote fonts, and the code as one unbroken run of digits
so a double-tap or a copy picks up exactly the code.

The colours are the shop's own (frontend/src/styles/index.css and the admin's
dark palette there), so the email looks like the site it came from.
"""

from html import escape
from typing import NamedTuple

# The page around the rows, the palette and the site address are shared with the
# order emails (app/services/orders/emails.py). Re-exported under the names this
# module has always had.
from app.services.email_page import (  # noqa: F401
    CREAM,
    DARK_BG,
    DARK_CARD,
    DARK_DIM,
    DARK_INK,
    INK,
    INK_DIM,
    LEAF,
    LINE,
    LIVE_SITE_URL,
    MINT,
    MINT_SOFT,
    PAPER,
    SHOP_NAME,
    TAGLINE,
    public_site_url,
)
from app.services.email_page import MONO as _MONO
from app.services.email_page import SANS as _SANS
from app.services.email_page import lead_row as _lead_row
from app.services.email_page import page as _page

# otp.SIGN_IN and otp.RESET_PASSWORD. otp imports this module, so it can't be
# imported back here.
_SIGN_IN = "sign_in"
_RESET_PASSWORD = "reset_password"

IGNORE = "If you didn't ask for this, you can ignore this email."

# The email sent instead of a code to an address with no account. The shop's
# /login page opens on its create-account form for ?mode=signup.
NO_ACCOUNT_SUBJECT = f"No {SHOP_NAME} account for this email"
NO_ACCOUNT_HEADING = "No account with this email"
CREATE_ACCOUNT = "Create an account"
SIGN_IN_ANOTHER_WAY = "Sign in another way"
SIGN_UP_PATH = "/login?mode=signup"
SIGN_IN_PATH = "/login"


class CodeEmail(NamedTuple):
    subject: str
    text: str
    html: str


class _Wording(NamedTuple):
    kind: str
    in_subject: str
    heading: str
    lead: str


# Signing up proves an email the same way adding one to an account does, so both
# read as a confirmation.
_CONFIRMING = _Wording(
    "confirmation code",
    "confirmation code",
    "Confirm your email",
    "Enter this code to confirm this email address.",
)
_WORDING = {
    _SIGN_IN: _Wording("sign-in code", "code", "Your sign-in code", "Enter this code to sign in."),
    _RESET_PASSWORD: _Wording(
        "password reset code",
        "password reset code",
        "Reset your password",
        "Enter this code to choose a new password.",
    ),
}


def build_code_email(
    code: str, purpose: str, ttl_minutes: int, site_url: str, *, production: bool = True
) -> CodeEmail:
    """The subject, plain text and HTML for one code."""
    wording = _WORDING.get(purpose, _CONFIRMING)
    subject = f"{code} is your {SHOP_NAME} {wording.in_subject}"
    lasts = f"It works for {ttl_minutes} minute{'s' if ttl_minutes != 1 else ''}."
    site = public_site_url(site_url, production=production)

    text = (
        f"Your {SHOP_NAME} {wording.kind} is: {code}\n"
        "\n"
        f"{lasts}\n"
        "\n"
        f"{IGNORE}\n"
        "\n"
        f"{SHOP_NAME}\n"
        f"{site}\n"
    )
    # Everything that goes into the page is escaped, the code too, though it is
    # only digits: the template should not depend on its callers being careful.
    rows = (
        _lead_row(wording.lead)
        + f"""<tr>
<td class="sw-pad" style="padding:0 28px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">
<tr>
<td class="sw-box sw-code" align="center" style="background-color:{MINT_SOFT}; border:2px solid {LEAF}; border-radius:12px; padding:18px 16px 18px 26px; font-family:{_MONO}; font-size:36px; line-height:44px; font-weight:700; letter-spacing:10px; color:{INK}; mso-line-height-rule:exactly;">{escape(code)}</td>
</tr>
</table>
</td>
</tr>
<tr>
<td class="sw-pad sw-ink" style="padding:22px 28px 6px 28px; font-family:{_SANS}; font-size:16px; line-height:24px; color:{INK};">{escape(lasts)}</td>
</tr>
"""
        + _ignore_row()
    )
    html = _page(
        heading=wording.heading,
        preheader=f"{code} is your code. {lasts}",
        rows=rows,
        site=site,
    )
    return CodeEmail(subject, text, html)


def build_no_account_email(purpose: str, site_url: str, *, production: bool = True) -> CodeEmail:
    """
    The email sent instead of a code when a sign-in or reset code is asked for an
    email with no account: it says so, and points to making one.

    It carries no code, and its links carry nothing about the person: the email
    is typed again on the shop, never put in a URL.
    """
    site = public_site_url(site_url, production=production)
    sign_up_url = f"{site}{SIGN_UP_PATH}"
    sign_in_url = f"{site}{SIGN_IN_PATH}"
    asked = (
        f"reset the password for a {SHOP_NAME} account with this email"
        if purpose == _RESET_PASSWORD
        else f"sign in to {SHOP_NAME} with this email"
    )
    lead = f"Someone, hopefully you, asked to {asked}, but there's no account for it."

    text = (
        f"{NO_ACCOUNT_HEADING}\n"
        "\n"
        f"{lead}\n"
        "\n"
        f"{CREATE_ACCOUNT}: {sign_up_url}\n"
        f"{SIGN_IN_ANOTHER_WAY}: {sign_in_url}\n"
        "\n"
        f"{IGNORE}\n"
        "\n"
        f"{SHOP_NAME}\n"
        f"{site}\n"
    )
    # A "bulletproof" button: the colour is on the cell as well as the link, so
    # Outlook, which ignores padding on links, still shows a filled button.
    rows = (
        _lead_row(lead)
        + f"""<tr>
<td class="sw-pad" style="padding:0 28px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0">
<tr>
<td class="sw-button" align="center" bgcolor="{LEAF}" style="background-color:{LEAF}; border-radius:999px; mso-padding-alt:14px 28px;">
<a class="sw-button-text" href="{escape(sign_up_url, quote=True)}" style="display:inline-block; padding:14px 28px; font-family:{_SANS}; font-size:16px; line-height:20px; font-weight:600; color:{PAPER}; text-decoration:none; border-radius:999px;">{escape(CREATE_ACCOUNT)}</a>
</td>
</tr>
</table>
</td>
</tr>
<tr>
<td class="sw-pad" style="padding:18px 28px 6px 28px; font-family:{_SANS}; font-size:15px; line-height:22px;">
<a class="sw-link" href="{escape(sign_in_url, quote=True)}" style="color:{LEAF}; text-decoration:underline;">{escape(SIGN_IN_ANOTHER_WAY)}</a>
</td>
</tr>
"""
        + _ignore_row(top="16px")
    )
    html = _page(
        heading=NO_ACCOUNT_HEADING,
        preheader=f"There's no {SHOP_NAME} account for this email yet.",
        rows=rows,
        site=site,
    )
    return CodeEmail(NO_ACCOUNT_SUBJECT, text, html)


def _ignore_row(top: str = "0") -> str:
    return f"""<tr>
<td class="sw-pad sw-dim" style="padding:{top} 28px 32px 28px; font-family:{_SANS}; font-size:14px; line-height:21px; color:{INK_DIM};">{escape(IGNORE)}</td>
</tr>
"""
