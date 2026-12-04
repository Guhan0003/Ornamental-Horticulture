import re
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# Plant pages live at the top level (/peace-lily), so a slug must not shadow a
# route the site itself uses. The six after "order" are the shop's own pages,
# linked from the footer (frontend/src/data/pages.js); add an address here
# whenever one is added there, or the plant with that slug becomes unreachable.
RESERVED_SLUGS = frozenset(
    {
        "admin",
        "api",
        "assets",
        "order",
        "about",
        "support",
        "privacy",
        "returns",
        "shipping",
        "terms",
        # The customer pages coming with accounts, cart and orders (M2–M4 in
        # ACCOUNTS_AND_ORDERS.md), reserved before they exist so no plant can
        # take the address first.
        "account",
        "login",
        "cart",
        "checkout",
        "orders",
        # Kept free for the shop's own payment pages (a PayU return lands on
        # /orders/<id> today).
        "payment",
        # The plants a shopper saved for later, signed in or not.
        "saved",
    }
)


def _check_slug(value: str) -> str:
    # A slug ends up in a printed QR code, so anything that needs URL-encoding,
    # contains a "/", or is empty would make a permanently broken address.
    if not SLUG_PATTERN.fullmatch(value):
        raise ValueError(
            "use lowercase letters, numbers and single hyphens, e.g. peace-lily"
        )
    if value in RESERVED_SLUGS:
        raise ValueError(f'"{value}" is used by the site itself; choose another address')
    return value


def Slug(max_length: int):
    """A URL-safe slug that fits its database column."""
    return Annotated[
        str, StringConstraints(max_length=max_length), AfterValidator(_check_slug)
    ]


def Text(max_length: int, *, required: bool = False):
    """
    A trimmed string with a length limit. Postgres rejects an over-long value
    with an error, which would surface as a 500 instead of a readable 422.
    """
    return Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1 if required else 0, max_length=max_length
        ),
    ]
