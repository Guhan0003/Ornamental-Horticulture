"""
Writing an amount of money the way the shop writes it.

Its own module, and importing nothing, because both the order emails and the
refund timeline need it and they cannot import each other: emails reads
orders.views, and orders.views reads orders.refunds, so anything those two share
has to sit below all of them.

Paise in, a string out. Never used to do arithmetic — money is added up as
integer paise everywhere else, and only becomes a string at the edge.
"""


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
