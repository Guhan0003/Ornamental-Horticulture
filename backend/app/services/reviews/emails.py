"""
"How are your new plants?": the one email that asks for a review, some hours
after an order is delivered. Built in the same page as the shop's other emails
(app/services/email_page.py).

The damaged-plant line is there because the Return Policy gives 48 hours to say
so, and this email arrives inside them.
"""

from typing import NamedTuple

from app.models.order import Order, OrderItem
from app.services.email_page import SHOP_NAME, button_row, lead_row, page, public_site_url

BUTTON = "Rate your plants"
DAMAGED = (
    "If anything arrived damaged, message us on WhatsApp within 48 hours of delivery "
    "and we'll put it right."
)


class ReviewEmail(NamedTuple):
    subject: str
    text: str
    html: str


def _plants(items: list[OrderItem]) -> list[str]:
    return list(dict.fromkeys(item.plant_name for item in items))


def build(
    order: Order, items: list[OrderItem], site_url: str, *, production: bool = True
) -> ReviewEmail:
    """`items` are the plants still to review."""
    site = public_site_url(site_url, production=production)
    link = f"{site}/orders/{order.public_id}"
    plants = _plants(items)
    heading = f"How is your {plants[0]}?" if len(plants) == 1 else "How are your new plants?"
    name = order.contact_name.split(" ")[0] if order.contact_name else ""
    lead = (
        f"Hi{' ' + name if name else ''}, we hope you're enjoying "
        f"{'it' if len(plants) == 1 else 'them'}. Your review helps us and other plant lovers, "
        "and takes a minute."
    )
    text = "\n".join(
        [heading, "", lead, "", f"{BUTTON}: {link}", "", DAMAGED, "", SHOP_NAME, site]
    )
    html = page(
        heading=heading,
        preheader=lead,
        rows=lead_row(lead) + button_row(link, BUTTON) + lead_row(DAMAGED),
        site=site,
    )
    return ReviewEmail(heading, text + "\n", html)
