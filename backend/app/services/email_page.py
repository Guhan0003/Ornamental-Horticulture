"""
The page every email from the shop is built in: the shop's name above a card that
holds the heading and the email's own rows, and a footer with the tagline and a
link to the shop. Shared by the code emails (accounts/otp_email.py) and the order
emails (orders/emails.py).

Built for email clients rather than browsers: tables for layout, styles inline,
no images, scripts or remote fonts, and a dark palette for clients that ask for
one. The colours are the shop's own (frontend/src/styles/index.css and the
admin's dark palette there), so the email looks like the site it came from.
"""

from html import escape
from urllib.parse import urlsplit

SHOP_NAME = "StomatalWorld"
# The line under the name on the home page (frontend/src/pages/Home.jsx).
TAGLINE = "Live plants, ready to take home."
# Where the links point in production when PUBLIC_SITE_URL is a development address.
LIVE_SITE_URL = "https://www.stomatalworld.app"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

# Light palette: index.css :root. Dark palette: index.css body.is-admin.
CREAM = "#f5f2e9"
PAPER = "#fffdf8"
INK = "#0c1f14"
INK_DIM = "#5b6a60"
LEAF = "#2e7a4c"
MINT = "#7fd6a2"
MINT_SOFT = "#cdeedb"
LINE = "#dfe0da"  # index.css --line (ink at 13%) laid over the paper
DARK_BG = "#0c1f14"
DARK_CARD = "#133024"
DARK_INK = "#f2efe4"
DARK_DIM = "#a9bcae"

SERIF = "'Fraunces', Georgia, 'Times New Roman', serif"
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', 'Courier New', monospace"


def public_site_url(configured: str, *, production: bool = True) -> str:
    """
    PUBLIC_SITE_URL without a trailing slash.

    In production a development address (localhost and the like) gives way to the
    live shop's: a customer should never be sent a localhost link. In development
    it is used as given, so the links can be followed on the machine that sent
    them. Anything that isn't a web address at all gives way to the live shop's
    in both.
    """
    try:
        parts = urlsplit(configured.strip())
        host = parts.hostname
    except ValueError:
        return LIVE_SITE_URL
    if parts.scheme not in ("http", "https") or not host:
        return LIVE_SITE_URL
    if production and host in _LOCAL_HOSTS:
        return LIVE_SITE_URL
    return configured.strip().rstrip("/")


def lead_row(lead: str) -> str:
    return f"""<tr>
<td class="sw-pad sw-dim" style="padding:0 28px 22px 28px; font-family:{SANS}; font-size:16px; line-height:24px; color:{INK_DIM};">{escape(lead)}</td>
</tr>
"""


def button_row(href: str, label: str) -> str:
    """The email's one button, as a table so Outlook draws it as one."""
    return f"""<tr>
<td class="sw-pad" style="padding:24px 28px 32px 28px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0">
<tr>
<td class="sw-button" align="center" bgcolor="{LEAF}" style="background-color:{LEAF}; border-radius:999px; mso-padding-alt:14px 28px;">
<a class="sw-button-text" href="{escape(href, quote=True)}" style="display:inline-block; padding:14px 28px; font-family:{SANS}; font-size:16px; line-height:20px; font-weight:600; color:{PAPER}; text-decoration:none; border-radius:999px;">{escape(label)}</a>
</td>
</tr>
</table>
</td>
</tr>
"""


def page(*, heading: str, preheader: str, rows: str, site: str) -> str:
    """
    The page around an email's own rows: the shop's name above a card holding the
    heading and the rows, and a footer with the tagline and a link to the shop.
    The rows come already escaped from their builder.
    """
    heading, preheader = escape(heading), escape(preheader)
    site_href = escape(site, quote=True)
    site_label = escape(urlsplit(site).netloc or site)
    shop = escape(SHOP_NAME)
    # Pads the preview text so the client doesn't fill the rest of the preview
    # line with the body ("StomatalWorld Your sign-in code Enter this...").
    filler = "&#847;&zwnj;&nbsp;" * 60

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="X-UA-Compatible" content="IE=edge">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<meta name="format-detection" content="telephone=no, date=no, address=no, email=no">
<title>{heading} | {shop}</title>
<style>
  :root {{ color-scheme: light dark; supported-color-schemes: light dark; }}
  a[x-apple-data-detectors] {{ color: inherit !important; text-decoration: none !important; }}
  @media (max-width: 520px) {{
    .sw-pad {{ padding-left: 22px !important; padding-right: 22px !important; }}
    .sw-code {{ font-size: 30px !important; letter-spacing: 6px !important; padding-left: 22px !important; }}
  }}
  @media (prefers-color-scheme: dark) {{
    .sw-bg {{ background-color: {DARK_BG} !important; }}
    .sw-card {{ background-color: {DARK_CARD} !important; border-color: {DARK_CARD} !important; }}
    .sw-ink {{ color: {DARK_INK} !important; }}
    .sw-dim {{ color: {DARK_DIM} !important; }}
    .sw-mark, .sw-link {{ color: {MINT} !important; }}
    .sw-box {{ background-color: {DARK_BG} !important; border-color: {MINT} !important; }}
    .sw-code {{ color: {DARK_INK} !important; }}
    .sw-button {{ background-color: {MINT} !important; }}
    .sw-button-text {{ color: {DARK_BG} !important; }}
    .sw-rule {{ border-color: #2a4a38 !important; }}
  }}
  [data-ogsc] .sw-ink, [data-ogsc] .sw-code {{ color: {DARK_INK} !important; }}
  [data-ogsc] .sw-dim {{ color: {DARK_DIM} !important; }}
  [data-ogsc] .sw-mark, [data-ogsc] .sw-link {{ color: {MINT} !important; }}
  [data-ogsc] .sw-button-text {{ color: {DARK_BG} !important; }}
  [data-ogsb] .sw-box {{ background-color: {DARK_BG} !important; }}
  [data-ogsb] .sw-button {{ background-color: {MINT} !important; }}
</style>
</head>
<body class="sw-bg" style="margin:0; padding:0; width:100%; background-color:{CREAM}; -webkit-text-size-adjust:100%; -ms-text-size-adjust:100%;">
<div style="display:none; font-size:1px; line-height:1px; max-height:0; max-width:0; opacity:0; overflow:hidden; mso-hide:all;">{preheader}{filler}</div>
<table role="presentation" class="sw-bg" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; background-color:{CREAM};">
<tr>
<td align="center" style="padding:32px 12px;">
<!--[if mso]><table role="presentation" width="480" cellpadding="0" cellspacing="0" border="0" align="center"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%; max-width:480px; margin:0 auto;">
<tr>
<td class="sw-pad" style="padding:0 28px 16px 28px; font-family:{SERIF}; font-size:24px; line-height:30px; letter-spacing:-0.3px;">
<span class="sw-mark" style="color:{LEAF};">{shop}</span>
</td>
</tr>
<tr>
<td class="sw-card" style="background-color:{PAPER}; border:1px solid {LINE}; border-radius:16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">
<tr>
<td class="sw-pad sw-ink" style="padding:32px 28px 8px 28px; font-family:{SERIF}; font-size:26px; line-height:32px; font-weight:400; color:{INK};">
<h1 class="sw-ink" style="margin:0; font-family:{SERIF}; font-size:26px; line-height:32px; font-weight:400; color:{INK};">{heading}</h1>
</td>
</tr>
{rows}</table>
</td>
</tr>
<tr>
<td class="sw-pad sw-dim" style="padding:20px 28px 0 28px; font-family:{SANS}; font-size:13px; line-height:20px; color:{INK_DIM};">
{shop} &middot; {escape(TAGLINE)}<br>
<a class="sw-link" href="{site_href}" style="color:{LEAF}; text-decoration:underline;">{site_label}</a>
</td>
</tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td>
</tr>
</table>
</body>
</html>
"""
