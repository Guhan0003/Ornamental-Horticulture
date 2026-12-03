"""
"Order received": sent once an order is placed (straight away when payment is on
confirmation, after the payment when it is paid online), to a customer with a
verified email. Number, plants, total, address, and a link to the order page.

Built in the same page as the code emails (app/services/email_page.py), so it
looks like the shop. An email that cannot be sent never fails the order: the
order is on the customer's account page either way, so the failure is logged and
the order goes on.

Sent through EMAIL_PROVIDER. In production a `console` provider sends nothing
(it would print the customer's address into the logs); in development it prints
the email in the terminal, so the whole flow can be tried locally.
"""

import logging
from html import escape
from typing import NamedTuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, OrderItem
from app.services.email_page import (
    INK,
    INK_DIM,
    LEAF,
    LINE,
    PAPER,
    SANS,
    SERIF,
    SHOP_NAME,
    lead_row,
    page,
    public_site_url,
)
from app.services.orders import statuses as s
from app.services.orders.views import items_of
from app.services.providers.email import get_email_sender

logger = logging.getLogger("stomatalworld.orders")

HEADING = "Order received"
DELIVERY_NOTE = "Delivery charges, if any, are confirmed with your order."


class OrderEmail(NamedTuple):
    subject: str
    text: str
    html: str


def rupees(minor: int) -> str:
    """Paise as the shop writes prices: ₹1,23,456 or ₹399.50, Indian grouping."""
    whole, paise = divmod(abs(minor), 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    sign = "-" if minor < 0 else ""
    return f"{sign}₹{digits}" + (f".{paise:02d}" if paise else "")


def _payment_line(order: Order) -> str:
    if order.payment_status == s.PAID:
        return f"Paid: {rupees(order.total_minor)}."
    return "Pay when the shop confirms your order. We'll be in touch on your mobile."


def _address_lines(order: Order) -> list[str]:
    lines = [order.recipient_name, order.line1, order.line2, order.landmark]
    lines.append(f"{order.city}, {order.state} {order.pincode}".strip())
    return [line for line in lines if line and line.strip()]


def _item_name(item: OrderItem) -> str:
    return f"{item.plant_name} ({item.variant_label})" if item.variant_label else item.plant_name


def build_order_received_email(
    order: Order, items: list[OrderItem], site_url: str, *, production: bool = True
) -> OrderEmail:
    site = public_site_url(site_url, production=production)
    order_url = f"{site}/orders/{order.public_id}"
    name = order.contact_name.split(" ")[0] if order.contact_name else ""
    lead = (
        f"Thank you{', ' + name if name else ''}. We've received your order "
        f"{order.number} and will confirm it soon."
    )
    subject = f"Order received: {order.number}"

    text_lines = [HEADING, "", lead, ""]
    for item in items:
        text_lines.append(
            f"{item.quantity} x {_item_name(item)}: {rupees(item.line_total_minor)}"
        )
    text_lines += [
        "",
        f"Total: {rupees(order.total_minor)}",
        DELIVERY_NOTE,
        _payment_line(order),
        "",
        "Delivering to:",
        *_address_lines(order),
        "",
        f"View your order: {order_url}",
        "",
        SHOP_NAME,
        site,
    ]
    text = "\n".join(text_lines) + "\n"

    item_rows = "".join(
        f"""<tr>
<td class="sw-ink" style="padding:10px 0; border-bottom:1px solid {LINE}; font-family:{SANS}; font-size:15px; line-height:22px; color:{INK};">{escape(_item_name(item))}<br><span class="sw-dim" style="color:{INK_DIM}; font-size:14px;">{item.quantity} &times; {escape(rupees(item.unit_price_minor))}</span></td>
<td class="sw-ink" align="right" style="padding:10px 0; border-bottom:1px solid {LINE}; font-family:{SANS}; font-size:15px; line-height:22px; color:{INK}; white-space:nowrap;">{escape(rupees(item.line_total_minor))}</td>
</tr>
"""
        for item in items
    )
    address_html = "<br>".join(escape(line) for line in _address_lines(order))
    rows = (
        lead_row(lead)
        + f"""<tr>
<td class="sw-pad" style="padding:0 28px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;">
{item_rows}<tr>
<td class="sw-ink" style="padding:14px 0 4px 0; font-family:{SERIF}; font-size:18px; line-height:24px; color:{INK};">Total</td>
<td class="sw-ink" align="right" style="padding:14px 0 4px 0; font-family:{SERIF}; font-size:18px; line-height:24px; color:{INK}; white-space:nowrap;">{escape(rupees(order.total_minor))}</td>
</tr>
</table>
</td>
</tr>
<tr>
<td class="sw-pad sw-dim" style="padding:4px 28px 0 28px; font-family:{SANS}; font-size:14px; line-height:21px; color:{INK_DIM};">{escape(DELIVERY_NOTE)}<br>{escape(_payment_line(order))}</td>
</tr>
<tr>
<td class="sw-pad sw-ink" style="padding:22px 28px 0 28px; font-family:{SANS}; font-size:15px; line-height:22px; color:{INK};"><strong>Delivering to</strong><br>{address_html}</td>
</tr>
<tr>
<td class="sw-pad" style="padding:24px 28px 32px 28px;">
<table role="presentation" cellpadding="0" cellspacing="0" border="0">
<tr>
<td class="sw-button" align="center" bgcolor="{LEAF}" style="background-color:{LEAF}; border-radius:999px; mso-padding-alt:14px 28px;">
<a class="sw-button-text" href="{escape(order_url, quote=True)}" style="display:inline-block; padding:14px 28px; font-family:{SANS}; font-size:16px; line-height:20px; font-weight:600; color:{PAPER}; text-decoration:none; border-radius:999px;">View your order</a>
</td>
</tr>
</table>
</td>
</tr>
"""
    )
    html = page(
        heading=HEADING,
        preheader=f"{order.number}: {rupees(order.total_minor)}. We'll confirm it soon.",
        rows=rows,
        site=site,
    )
    return OrderEmail(subject, text, html)


def deliver_order_received(db: Session, order: Order) -> bool:
    """
    Send "Order received" if the order has a verified email to send it to.
    Returns whether there was one to send. Raises when the provider did not take
    it, so the after-payment trigger can try again (orders/after_payment.py).
    """
    if not order.contact_email:
        return False
    if settings.EMAIL_PROVIDER == "console" and settings.is_production:
        return False
    email = build_order_received_email(
        order, items_of(db, order), settings.PUBLIC_SITE_URL, production=settings.is_production
    )
    get_email_sender().send(order.contact_email, email.subject, email.text, email.html)
    return True


def send_order_received(db: Session, order: Order) -> bool:
    """
    deliver_order_received for an order placed without online payment, where
    nothing will try again. Returns whether it was handed to the provider. Never
    raises.
    """
    try:
        return deliver_order_received(db, order)
    except Exception:  # noqa: BLE001 - an email must never fail an order
        logger.warning("Order %s: the 'Order received' email was not sent.", order.number, exc_info=True)
        return False
