"""
Whether the shop has seen an order yet: the count on the dashboard bar.

An order is unseen until the shop presses Noted on it, which moves it from
placed to confirmed (and stamps confirmed_at, the time it was noted). Opening
or reading it doesn't count: only the shop saying so does. Awaiting payment
isn't an order yet, and a cancelled order needs nothing more, so neither is
ever unseen.
"""

from app.models.order import Order
from app.services.orders import statuses as s


def unseen_clause():
    """The WHERE for unseen orders: paid (or to be paid to the shop), not yet noted."""
    return Order.status == s.PLACED
