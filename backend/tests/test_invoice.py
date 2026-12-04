"""
The invoice: a PDF of a paid order, for the customer to keep and the shop to send.

The file is checked as a PDF (its cross-reference table points at every object),
and for what it says: the numbers, the plants, the offer, the totals and the
payment. Nothing here reaches PayU: payments are the simulated ones.
"""

import re

from app.services import pdf
from app.services.orders.invoice import rupees
from tests.test_order_board import make_order
from tests.test_orders import (  # noqa: F401
    ADMIN,
    ORDERS,
    admin_move,
    customer,
    detail,
    pay_on_confirmation,
    placed,
    shop,
    simulated,
)


def invoice(shop, headers, public_id):
    return shop.client.get(f"{ORDERS}/{public_id}/invoice", headers=headers)


def text_of(data: bytes) -> str:
    """Every string the PDF draws, in order, one per line (its streams are plain)."""
    return "\n".join(
        part.decode("cp1252").replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
        for part in re.findall(rb"\(((?:\\.|[^\\)])*)\) Tj", data)
    )


def assert_sound_pdf(data: bytes):
    assert data.startswith(b"%PDF-1.4\n")
    assert data.rstrip().endswith(b"%%EOF")
    start = int(re.search(rb"startxref\n(\d+)\n", data).group(1))
    assert data[start:].startswith(b"xref\n")
    count = int(re.search(rb"xref\n0 (\d+)\n", data).group(1))
    entries = re.findall(rb"(\d{10}) 00000 n \n", data[start:])
    assert len(entries) == count - 1
    for number, offset in enumerate(entries, start=1):
        assert data[int(offset):].startswith(f"{number} 0 obj\n".encode())


def paid_order(shop, customer):
    """Asha's Peace Lily (MRP 499, sold at 399), paid with the test payment."""
    asha, headers = customer()
    order = placed(shop, asha, headers)
    url = f"{ORDERS}/{order['public_id']}"
    payment = shop.client.post(f"{url}/pay", headers=headers).json()
    paid = shop.client.post(
        f"{url}/pay/simulate", headers=headers, json={"payment_id": payment["payment_id"], "outcome": "success"}
    )
    assert paid.status_code == 200, paid.text
    return order, headers, payment


def test_a_paid_order_downloads_a_sound_invoice(shop, customer, simulated):
    order, headers, payment = paid_order(shop, customer)
    assert shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()["can_invoice"] is True

    response = invoice(shop, headers, order["public_id"])

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="StomatalWorld-invoice-{order["number"]}.pdf"'
    )
    assert "no-store" in response.headers["cache-control"]
    # The shop is another address: it may read the file's name only when told so.
    across = shop.client.get(
        f"{ORDERS}/{order['public_id']}/invoice", headers={**headers, "Origin": "http://localhost:5173"}
    )
    assert "content-disposition" in across.headers["access-control-expose-headers"].lower()
    assert_sound_pdf(response.content)
    words = text_of(response.content)
    assert "INVOICE" in words
    assert "INV-" + order["number"].removeprefix("SW-") in words
    assert order["number"] in words
    assert "Peace Lily" in words
    # The offer: MRP Rs. 499, paid Rs. 399.
    assert "MRP" in words
    assert "Rs. 499.00" in words
    assert "Offer discount" in words
    assert "– Rs. 100.00" in words
    assert words.count("Rs. 399.00") >= 3  # price, amount, total (and paid)
    assert "Balance due" in words and "Rs. 0.00" in words
    assert payment["payment_id"] in words  # the transaction id
    assert "Free" in words  # delivery


def test_no_offer_means_no_mrp_and_no_discount(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers, "zz-plant")
    url = f"{ORDERS}/{order['public_id']}"
    payment = shop.client.post(f"{url}/pay", headers=headers).json()
    shop.client.post(f"{url}/pay/simulate", headers=headers, json={"payment_id": payment["payment_id"], "outcome": "success"})

    words = text_of(invoice(shop, headers, order["public_id"]).content)

    assert "ZZ Plant" in words
    assert "MRP" not in words
    assert "Offer discount" not in words
    assert "Rs. 299.00" in words


def test_no_invoice_before_payment_or_once_cancelled(shop, customer, simulated):
    asha, headers = customer()
    order = placed(shop, asha, headers)

    response = invoice(shop, headers, order["public_id"])
    assert response.status_code == 409
    assert detail(response)["code"] == "invoice_not_ready"
    assert shop.client.get(f"{ORDERS}/{order['public_id']}", headers=headers).json()["can_invoice"] is False

    shop.client.post(f"{ORDERS}/{order['public_id']}/cancel", headers=headers, json={"reason": ""})
    response = invoice(shop, headers, order["public_id"])
    assert response.status_code == 409
    assert "cancelled" in detail(response)["message"]


def test_an_order_paid_to_the_shop_says_so(shop, customer):
    asha, headers = customer()
    order = placed(shop, asha, headers)  # pay on confirmation: due
    marked = shop.client.post(f"{ADMIN}/{order['public_id']}/payment", headers=shop.admin, json={"status": "paid"})
    assert marked.status_code == 200, marked.text

    response = invoice(shop, headers, order["public_id"])

    assert response.status_code == 200, response.text
    assert "Collected by the shop" in text_of(response.content)


def test_only_the_customer_and_the_shop_can_have_it(shop, customer, simulated):
    order, headers, _ = paid_order(shop, customer)
    _, ravi_headers = customer(email="ravi@example.com", phone="+919812345678")

    assert shop.client.get(f"{ORDERS}/{order['public_id']}/invoice").status_code == 401
    assert invoice(shop, ravi_headers, order["public_id"]).status_code == 404
    # The shop's own route: the admin login only.
    admin_url = f"{ADMIN}/{order['public_id']}/invoice"
    assert shop.client.get(admin_url, headers=headers).status_code == 401
    by_shop = shop.client.get(admin_url, headers=shop.admin)
    assert by_shop.status_code == 200
    assert_sound_pdf(by_shop.content)
    assert shop.client.get(f"{ADMIN}/{order['public_id']}", headers=shop.admin).json()["can_invoice"] is True


def test_many_plants_run_on_to_a_second_page(shop, db_session):
    lines = tuple((f"plant-{n}", f"Plant number {n}", "4-inch pot", 19900, 1) for n in range(40))
    order = make_order(db_session, lines=lines)
    db_session.commit()

    response = shop.client.get(f"{ADMIN}/{order.public_id}/invoice", headers=shop.admin)

    assert response.status_code == 200, response.text
    assert_sound_pdf(response.content)
    words = text_of(response.content)
    assert "Page 2 of 2" in words or "Page 2 of 3" in words
    assert "Plant number 39" in words
    assert rupees(19900 * 40) in words


def test_names_the_fonts_cant_draw_never_break_it(shop, db_session):
    order = make_order(db_session, name="லக்ஷ்மி (Lakshmi)", lines=(("rose", "Rose (red) \\ «Ø»", "", 9900, 1),))
    db_session.commit()

    response = shop.client.get(f"{ADMIN}/{order.public_id}/invoice", headers=shop.admin)

    assert response.status_code == 200, response.text
    assert_sound_pdf(response.content)
    assert "(Lakshmi)" in text_of(response.content)


def test_rupees_and_the_writer():
    assert rupees(0) == "Rs. 0.00"
    assert rupees(39950) == "Rs. 399.50"
    assert rupees(123456789) == "Rs. 12,34,567.89"
    assert rupees(-10000) == "–Rs. 100.00"
    # Helvetica: digits are 556 thousandths, the space 278.
    assert pdf.text_width("10 00", 10) == (556 * 4 + 278) * 10 / 1000
    assert pdf.wrap("a long plant name", pdf.text_width("a long", 10), 10) == ["a long", "plant", "name"]
    assert pdf.encode("₹ ok") == b"? ok"
