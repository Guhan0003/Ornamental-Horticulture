"""
The invoice for a paid order, as a PDF the customer (or the shop) can keep and print.

    can_invoice(order)        paid, and neither awaiting payment nor cancelled
    invoice_pdf(db, order)    the file's bytes
    pdf_response(db, order)   the route's answer: the file, or 409 invoice_not_ready

Everything on it comes from what the order stored when it was placed and paid:
each line's name, size, price and MRP, the totals, the addresses, and the
payment's record (PayU's transaction and payment ids, the bank's reference).
Nothing is looked up in today's catalogue, so an invoice printed a year later
says exactly what the customer paid. The figures are checked to add up
(money.totals_problem) before anything is drawn: a wrong invoice is never sent.

The seller's phone and email are the ones the shop set on the dashboard's
Settings page (the site's built-in ones until then). A postal address and a
GSTIN are printed only when INVOICE_ADDRESS and INVOICE_GSTIN are set: none is
ever made up.

Dates are India's (IST). One A4 page; a long order runs on to more pages, the
table's heading repeated on each.
"""

from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.order import Order, Payment, PaymentRecord
from app.services import site_settings
from app.services.email_page import SHOP_NAME, TAGLINE, public_site_url
from app.services.orders import statuses as s
from app.services.orders.numbering import IST
from app.services.pdf import A4, Document, Page, text_width, wrap

INVOICE_NOT_READY = "invoice_not_ready"

# The shop's contact until one is saved on the dashboard's Settings page. Kept
# in step with frontend/src/data/contact.js, where the site's own copy lives.
DEFAULT_PHONE = "+91 86087 05789"
DEFAULT_EMAIL = "contact@stomatalworld.app"

# The shop's colours (email_page.py): dark green for the name and headings, a
# leaf green for accents, a pale tint behind the table's heading. Body text is
# black on white, so the page prints well on any printer.
INK = "#0c1f14"
LEAF = "#2e7a4c"
MINT = "#7fd6a2"
TEXT = "#111111"
MUTED = "#5b6a60"
RULE = "#d3d9d4"
TINT = "#edf5ef"

PROVIDERS = {"payu": "PayU", "razorpay": "Razorpay", "simulated": "Test payment"}
# How the customer paid, as PayU (UPI, CC …) or Razorpay (upi, card …) names it.
METHODS = {
    "upi": "UPI",
    "cc": "Credit card",
    "dc": "Debit card",
    "card": "Card",
    "nb": "Net banking",
    "netbanking": "Net banking",
    "cash": "Wallet",
    "wallet": "Wallet",
    "emi": "EMI",
    "bnpl": "Pay later",
    "paylater": "Pay later",
    "test": "Test",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# The page, in points from the top-left corner (pdf.py).
WIDTH, HEIGHT = A4
LEFT = 48
RIGHT = WIDTH - 48
# Content stops here; the footer sits below it.
BOTTOM = HEIGHT - 104

# The items table's columns: where each starts (text) or ends (numbers).
COL_NUM = LEFT + 8
COL_PLANT = LEFT + 28
COL_MRP = 332
COL_PRICE = 408
COL_QTY = 448
COL_AMOUNT = RIGHT - 8
PLANT_WIDTH = COL_MRP - 70 - COL_PLANT

BODY = 9.5
SMALL = 8.5
LABEL = 7.5


class InvoiceError(RuntimeError):
    """The order's money doesn't add up, so no invoice is drawn for it."""


def can_invoice(order: Order) -> bool:
    """Paid, and a real order: not still awaiting payment, not cancelled."""
    return order.payment_status == s.PAID and order.status not in (s.AWAITING_PAYMENT, s.CANCELLED)


def invoice_number(order: Order) -> str:
    """INV- and the order's number without its SW-: SW-261203-0001 is INV-261203-0001."""
    return "INV-" + order.number.removeprefix("SW-")


def filename(order: Order) -> str:
    return f"StomatalWorld-invoice-{order.number}.pdf"


def pdf_response(db: Session, order: Order) -> Response:
    """The invoice as a download, or 409 invoice_not_ready until the order is paid."""
    if not can_invoice(order):
        message = (
            "This order was cancelled, so it has no invoice."
            if order.status == s.CANCELLED
            else "The invoice is ready once the order is paid."
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": INVOICE_NOT_READY, "message": message},
        )
    return Response(
        content=invoice_pdf(db, order),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename(order)}"',
            "Cache-Control": "private, no-store",
        },
    )


# ---------------------------------------------------------------- words and numbers


def rupees(minor: int) -> str:
    """Paise as an invoice writes them: Rs. 12,34,567.00, Indian grouping, always the paise."""
    whole, paise = divmod(abs(minor), 100)
    digits = str(whole)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([head, *pairs, tail])
    return f"{'–' if minor < 0 else ''}Rs. {digits}.{paise:02d}"


def _ist(moment: datetime) -> datetime:
    # SQLite hands back times without a zone; they were written in UTC.
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(IST)


def day(moment: datetime) -> str:
    """3 Dec 2026, in India. Month names written out here, whatever the server's locale."""
    local = _ist(moment)
    return f"{local.day} {MONTHS[local.month - 1]} {local.year}"


def when(moment: datetime) -> str:
    """3 Dec 2026, 4:05 pm, in India."""
    local = _ist(moment)
    hour = local.hour % 12 or 12
    return f"{day(moment)}, {hour}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"


def phone(number: str | None) -> str:
    """+919876543210 as +91 98765 43210; anything else as it is."""
    number = (number or "").strip()
    if len(number) == 13 and number.startswith("+91") and number[1:].isdigit():
        return f"+91 {number[3:8]} {number[8:]}"
    return number


# ---------------------------------------------------------------- what goes on it


def _paid_by(db: Session, order: Order) -> tuple[Payment | None, PaymentRecord | None]:
    """
    The payment that paid for the order: its first that succeeded. A later one
    is money to go back (a refund due), not what this invoice is for.
    """
    row = db.execute(
        select(Payment, PaymentRecord)
        .outerjoin(PaymentRecord, PaymentRecord.payment_id == Payment.id)
        .where(Payment.order_id == order.id, Payment.status == "succeeded")
        .order_by(Payment.created_at, Payment.id)
        .limit(1)
    ).first()
    return (row[0], row[1]) if row else (None, None)


def _payment_rows(order: Order, payment: Payment | None, record: PaymentRecord | None) -> tuple[list, str]:
    """The payment block's rows, and the word after "Paid" in the totals."""
    provider = payment.provider if payment else order.payment_provider
    paid_at = (record.paid_at if record else None) or order.paid_at
    if provider in ("manual", "none"):
        rows = [("Paid via", "Collected by the shop")]
        if paid_at:
            rows.append(("Paid on", when(paid_at)))
        return rows, "to the shop"
    raw_method = (record.method if record and record.method else (payment.method if payment else "")) or ""
    method = METHODS.get(raw_method.strip().lower(), raw_method.strip())
    name = PROVIDERS.get(provider, provider.title())
    rows = [
        ("Paid via", f"{name} · {method}" if method else name),
        ("Transaction ID", payment.provider_order_id if payment else ""),
        ("Payment ID", payment.provider_payment_id if payment else ""),
        ("Bank ref", record.bank_ref if record else ""),
        ("Paid on", when(paid_at) if paid_at else ""),
    ]
    return [(label, value) for label, value in rows if value], f"· {method or name}"


def _seller(db: Session) -> dict:
    """
    The shop's name and contact. A value saved on the Settings page wins; one
    never saved is the site's built-in; one saved empty means "show nothing".
    """
    saved = site_settings.read(db)
    # Always the live address: an invoice is a record to keep, not a link to
    # follow on the machine that made it, so it never says localhost.
    site = public_site_url(settings.PUBLIC_SITE_URL, production=True)
    address = [line.strip() for line in settings.INVOICE_ADDRESS.replace("\\n", "\n").splitlines()]
    return {
        "phone": DEFAULT_PHONE if saved.phone is None else saved.phone,
        "email": DEFAULT_EMAIL if saved.email is None else saved.email,
        "site": urlsplit(site).netloc or site,
        "address": [line for line in address if line],
        "gstin": settings.INVOICE_GSTIN.strip(),
    }


def _ship_to(order: Order) -> list[tuple[str, bool]]:
    district = order.district if order.district and order.district != order.city else ""
    place = ", ".join(part for part in (order.city, district, order.state) if part)
    return [
        (order.recipient_name, True),
        (phone(order.recipient_phone), False),
        (order.line1, False),
        (order.line2, False),
        (f"Landmark: {order.landmark}" if order.landmark else "", False),
        (f"{place} {order.pincode}".strip(), False),
        ("India" if order.country == "IN" else order.country, False),
    ]


# ---------------------------------------------------------------- drawing


def _logo(page: Page, x: float, y: float, size: float) -> None:
    """The leaf mark (frontend/public/favicon.svg), drawn on its own 64 × 64 grid."""
    scale = size / 64
    page.rounded_rect(x, y, size, size, 14 * scale, fill=INK)
    inner = (x + 8 * scale, y + 8 * scale)
    leaf = [
        ("M", 40, 8),
        ("C", 40, 8, 38, 30, 26, 38),
        ("C", 18, 43.3, 10, 40, 10, 40),
        ("C", 10, 40, 12, 18, 24, 10),
        ("C", 32, 4.7, 40, 8, 40, 8),
        ("Z",),
    ]
    vein = [("M", 34, 14), ("C", 34, 14, 20, 24, 8, 44)]
    page.path(leaf, stroke=MINT, width=2.8, origin=inner, scale=scale, join="round")
    page.path(vein, stroke=MINT, width=2.8, origin=inner, scale=scale, cap="round")


def _label(page: Page, x: float, y: float, text: str) -> None:
    page.text(x, y, text.upper(), size=LABEL, bold=True, color=LEAF)


def _block(page: Page, x: float, y: float, width: float, label: str, lines: list[tuple[str, bool]]) -> float:
    """A labelled block of lines (bold or not), wrapped to `width`. Returns where it ends."""
    _label(page, x, y, label)
    y += 15
    for text, bold in lines:
        if not text:
            continue
        for part in wrap(text, width, BODY, bold):
            page.text(x, y, part, size=BODY, bold=bold, color=INK if bold else TEXT)
            y += 13
    return y


class _Sheet:
    """The pages being drawn, and how far down the current one has got."""

    def __init__(self, doc: Document, number: str):
        self.doc = doc
        self.number = number
        self.page = doc.add_page()
        self.y = 0.0

    def fits(self, height: float) -> bool:
        return self.y + height <= BOTTOM

    def next_page(self) -> None:
        """A further page, with a small heading that says whose it is."""
        self.page = self.doc.add_page()
        _logo(self.page, LEFT, 36, 22)
        self.page.text(LEFT + 30, 52, SHOP_NAME, size=11, bold=True, color=INK)
        self.page.text(RIGHT, 52, f"Invoice {self.number} (continued)", size=SMALL, color=MUTED, align="right")
        self.page.line(LEFT, 70, RIGHT, 70, color=LEAF, width=1)
        self.y = 90


def _header(sheet: _Sheet, order: Order, seller: dict, invoice_no: str, issued: datetime) -> None:
    page = sheet.page
    _logo(page, LEFT, 40, 42)
    page.text(LEFT + 54, 60, SHOP_NAME, size=18, bold=True, color=INK)
    page.text(LEFT + 54, 76, TAGLINE.rstrip("."), size=9, color=MUTED)
    page.text(RIGHT, 62, "INVOICE", size=22, bold=True, color=INK, align="right")
    paid_width = text_width("PAID", 7.5, True) + 16
    page.rounded_rect(RIGHT - paid_width, 70, paid_width, 14, 7, stroke=LEAF, width=0.9)
    page.text(RIGHT - paid_width / 2, 80, "PAID", size=7.5, bold=True, color=LEAF, align="center")
    page.line(LEFT, 100, RIGHT, 100, color=LEAF, width=1.2)

    # From: the shop. Beside it, the invoice's numbers and dates.
    lines = [(SHOP_NAME, True), *[(line, False) for line in seller["address"]]]
    if seller["phone"]:
        lines.append((f"Phone: {seller['phone']}", False))
    if seller["email"]:
        lines.append((f"Email: {seller['email']}", False))
    lines.append((f"Web: {seller['site']}", False))
    if seller["gstin"]:
        lines.append((f"GSTIN: {seller['gstin']}", False))
    left_end = _block(page, LEFT, 124, 270, "From", lines)

    meta = [
        ("Invoice no.", invoice_no),
        ("Invoice date", day(issued)),
        ("Order no.", order.number),
        ("Order date", day(order.placed_at)),
    ]
    y = 124 + 15
    for label, value in meta:
        page.text(360, y, label, size=BODY, color=MUTED)
        page.text(RIGHT, y, value, size=BODY, bold=True, color=INK, align="right")
        y += 15
    y = max(left_end, y) + 14

    # Bill to and Ship to.
    bill = [
        (order.contact_name, True),
        (phone(order.contact_phone), False),
        (order.contact_email or "", False),
    ]
    split = LEFT + 250
    bill_end = _block(page, LEFT, y, 230, "Bill to", bill)
    ship_end = _block(page, split, y, RIGHT - split, "Ship to", _ship_to(order))
    sheet.y = max(bill_end, ship_end) + 12


def _on_offer(item) -> bool:
    return bool(item.original_price_minor and item.original_price_minor > item.unit_price_minor)


def _table_head(sheet: _Sheet, show_mrp: bool) -> None:
    """The table's heading. The MRP column is headed only when some plant was on offer."""
    page, y = sheet.page, sheet.y
    page.rect(LEFT, y, RIGHT - LEFT, 20, fill=TINT)
    base = y + 13
    for x, text, align in (
        (COL_NUM, "#", "left"),
        (COL_PLANT, "Plant", "left"),
        (COL_MRP, "MRP" if show_mrp else "", "right"),
        (COL_PRICE, "Price", "right"),
        (COL_QTY, "Qty", "right"),
        (COL_AMOUNT, "Amount", "right"),
    ):
        if text:
            page.text(x, base, text.upper(), size=LABEL, bold=True, color=INK, align=align)
    sheet.y = y + 20


def _items(sheet: _Sheet, items: list) -> None:
    show_mrp = any(_on_offer(item) for item in items)
    _table_head(sheet, show_mrp)
    for index, item in enumerate(items, start=1):
        name = f"{item.plant_name} · {item.variant_label}" if item.variant_label else item.plant_name
        lines = wrap(name, PLANT_WIDTH, BODY)
        height = 16 + 12 * len(lines)
        if not sheet.fits(height):
            sheet.next_page()
            _table_head(sheet, show_mrp)
        page, y = sheet.page, sheet.y
        base = y + 17
        page.text(COL_NUM, base, str(index), size=BODY, color=MUTED)
        for offset, line in enumerate(lines):
            page.text(COL_PLANT, base + 12 * offset, line, size=BODY, color=TEXT)
        if _on_offer(item):
            page.text(COL_MRP, base, rupees(item.original_price_minor), size=BODY, color=MUTED, align="right")
        page.text(COL_PRICE, base, rupees(item.unit_price_minor), size=BODY, color=TEXT, align="right")
        page.text(COL_QTY, base, str(item.quantity), size=BODY, color=TEXT, align="right")
        page.text(COL_AMOUNT, base, rupees(item.line_total_minor), size=BODY, color=TEXT, align="right")
        page.line(LEFT, y + height, RIGHT, y + height, color=RULE, width=0.6)
        sheet.y = y + height


def _totals_and_payment(sheet: _Sheet, order: Order, items: list, payment_rows: list, paid_word: str) -> None:
    """
    The totals on the right, the payment on the left, side by side. The figures
    are the order's own (its lines, subtotal, delivery and total), already
    checked to add up; only the MRP total and the offer discount are worked out
    here, from each line's stored MRP.
    """
    at_mrp = sum(max(item.original_price_minor or 0, item.unit_price_minor) * item.quantity for item in items)
    discount = at_mrp - order.subtotal_minor
    rows: list[tuple[str, str, str]] = []  # (label, value, style)
    if discount > 0:
        rows.append(("Items at MRP", rupees(at_mrp), "plain"))
        rows.append(("Offer discount", f"– {rupees(discount)}", "saving"))
    rows.append(("Subtotal", rupees(order.subtotal_minor), "plain"))
    rows.append(("Delivery", rupees(order.delivery_fee_minor) if order.delivery_fee_minor else "Free", "plain"))
    rows.append(("Total", rupees(order.total_minor), "total"))
    rows.append((f"Paid {paid_word}".strip(), rupees(order.total_minor), "plain"))
    rows.append(("Balance due", rupees(0), "bold"))

    totals_height = 16 * len(rows) + 18
    payment_height = 15 + 14 * len(payment_rows) + 20
    if not sheet.fits(max(totals_height, payment_height) + 16):
        sheet.next_page()
    page = sheet.page
    top = sheet.y + 22

    # The totals.
    label_x = 352
    y = top
    for label, value, style in rows:
        if style == "total":
            y += 4
            page.rounded_rect(label_x - 8, y - 13, RIGHT - label_x + 8, 21, 4, fill=TINT)
            page.text(label_x, y + 1, label, size=11, bold=True, color=INK)
            page.text(COL_AMOUNT, y + 1, value, size=11, bold=True, color=INK, align="right")
            y += 22
            continue
        bold = style == "bold"
        color = LEAF if style == "saving" else TEXT
        page.text(label_x, y, label, size=BODY, bold=bold, color=MUTED if style == "plain" else color)
        page.text(COL_AMOUNT, y, value, size=BODY, bold=bold, color=color, align="right")
        y += 16
    totals_end = y

    # The payment.
    _label(page, LEFT, top, "Payment")
    y = top + 15
    for label, value in payment_rows:
        page.text(LEFT, y, label, size=BODY, color=MUTED)
        parts = wrap(value, 300 - (LEFT + 82), BODY)
        for part in parts:
            page.text(LEFT + 82, y, part, size=BODY, color=TEXT)
            y += 13
        y += 1
    sheet.y = max(totals_end, y)


def _footers(doc: Document, seller: dict) -> None:
    """Every page's foot: the thanks, the no-signature line, the shop's contact, and the page."""
    contact = " · ".join(part for part in (seller["phone"], seller["email"], seller["site"]) if part)
    count = len(doc.pages)
    for number, page in enumerate(doc.pages, start=1):
        page.line(LEFT, HEIGHT - 86, RIGHT, HEIGHT - 86, color=RULE, width=0.8)
        page.text(LEFT, HEIGHT - 68, f"Thank you for growing with {SHOP_NAME}.", size=10, bold=True, color=INK)
        page.text(
            LEFT, HEIGHT - 54, "This is a computer-generated invoice and needs no signature.", size=SMALL, color=MUTED
        )
        page.text(LEFT, HEIGHT - 41, contact, size=SMALL, color=MUTED)
        if count > 1:
            page.text(RIGHT, HEIGHT - 41, f"Page {number} of {count}", size=SMALL, color=MUTED, align="right")


def invoice_pdf(db: Session, order: Order) -> bytes:
    """
    The invoice's bytes. Raises InvoiceError when the order's money doesn't add
    up (which the database's own checks should make impossible): better no
    invoice than a wrong one.
    """
    # Here rather than at the top: money reads views, and views reads this module.
    from app.services.orders import money, views

    problem = money.totals_problem(db, order)
    if problem:
        raise InvoiceError(f"{order.number}: {problem}")
    items = views.items_of(db, order)
    payment, record = _paid_by(db, order)
    payment_rows, paid_word = _payment_rows(order, payment, record)
    seller = _seller(db)
    invoice_no = invoice_number(order)
    issued = order.paid_at or (record.paid_at if record else None) or order.placed_at

    doc = Document(title=f"Invoice {invoice_no} · {SHOP_NAME}", author=SHOP_NAME, created=_ist(issued))
    sheet = _Sheet(doc, invoice_no)
    _header(sheet, order, seller, invoice_no, issued)
    _items(sheet, items)
    _totals_and_payment(sheet, order, items, payment_rows, paid_word)
    _footers(doc, seller)
    return doc.render()
