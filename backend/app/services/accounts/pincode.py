"""
India's states, and what a pincode says about where it is.

Two uses. An address's state is checked against the real list and stored in one
spelling, so "tamil nadu", "Tamil  Nadu" and "Tamil Nadu" are the same place for
the delivery estimate now and for anything that counts orders by state later.
And a pincode's first two digits name its postal circle, which is enough to
suggest the state while someone is typing, and to tell the near delivery window
from the far one the same way the shop's product pages do.
"""

import re

# The 28 states and 8 union territories, in the spelling India Post uses.
STATES = (
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
)
UNION_TERRITORIES = (
    "Andaman and Nicobar Islands",
    "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi",
    "Jammu and Kashmir",
    "Ladakh",
    "Lakshadweep",
    "Puducherry",
)
STATES_AND_UNION_TERRITORIES = STATES + UNION_TERRITORIES

# Old names and everyday ones that people still type, and that mean exactly one
# place. Anything not here or in the list above is refused rather than guessed at.
_ALIASES = {
    "orissa": "Odisha",
    "pondicherry": "Puducherry",
    "uttaranchal": "Uttarakhand",
    "new delhi": "Delhi",
    "nct of delhi": "Delhi",
    "andaman and nicobar": "Andaman and Nicobar Islands",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
}


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("&", " and ")).strip().lower()


_CANONICAL = {_key(name): name for name in STATES_AND_UNION_TERRITORIES}
_CANONICAL.update(_ALIASES)


def canonical_state(value: str) -> str | None:
    """The state or union territory in its stored spelling, or None if it isn't one."""
    return _CANONICAL.get(_key(value))


# ------------------------------------------------------------------ delivery

# The states with the shorter delivery window. This mirrors NEAR_STATES in
# frontend/src/lib/delivery.js, which shows the estimate on every plant page:
# the two must change together, or a customer is promised one window on the
# plant and another at checkout.
#
# Puducherry is here because the frontend decides by pincode, and every part of
# Puducherry (605 and 609 among Tamil Nadu's digits, Mahe at 673 in Kerala's,
# Yanam at 533 in Andhra Pradesh's) already gets the short window there.
NEAR_STATES = frozenset(
    {"Tamil Nadu", "Andhra Pradesh", "Kerala", "Karnataka", "Puducherry"}
)
# The same states by the first two digits of their pincodes, as delivery.js has them.
NEAR_PREFIXES = frozenset(
    {"51", "52", "53", "56", "57", "58", "59", "60", "61", "62", "63", "64", "67", "68", "69"}
)

NEAR = {"region": "near", "estimate": "1–3 working days"}
FAR = {"region": "far", "estimate": "2–5 working days"}


def delivery_for_state(state: str) -> dict:
    """The delivery window for an address, from its (canonical) state."""
    return dict(NEAR if state in NEAR_STATES else FAR)


def delivery_for_pincode(pincode: str) -> dict:
    """The delivery window for a bare pincode, decided exactly as delivery.js does."""
    return dict(NEAR if pincode[:2] in NEAR_PREFIXES else FAR)


# ------------------------------------------------------------------ pincodes

_PINCODE = re.compile(r"[1-9]\d{5}")


def is_pincode(value: str) -> bool:
    """Six digits, and the first is never 0."""
    return bool(_PINCODE.fullmatch(value))


# What the first two digits of a pincode say, from India Post's postal circles.
# Approximate, and meant only to suggest: a circle follows the post office's
# map, not the state's, so towns near a border can belong to the neighbour's
# circle, and a few union territories sit inside a state's digits. The usual
# state comes first. 90–99 are the Army Postal Service, and some prefixes are
# not used at all; both give no suggestion.
_CIRCLES: dict[str, tuple[str, ...]] = {
    "11": ("Delhi",),
    "12": ("Haryana",),
    "13": ("Haryana",),
    "14": ("Punjab",),
    "15": ("Punjab",),
    "16": ("Punjab", "Chandigarh"),
    "17": ("Himachal Pradesh",),
    "18": ("Jammu and Kashmir",),
    "19": ("Jammu and Kashmir", "Ladakh"),
    "20": ("Uttar Pradesh",),
    "21": ("Uttar Pradesh",),
    "22": ("Uttar Pradesh",),
    "23": ("Uttar Pradesh",),
    "24": ("Uttar Pradesh", "Uttarakhand"),
    "25": ("Uttar Pradesh",),
    "26": ("Uttarakhand", "Uttar Pradesh"),
    "27": ("Uttar Pradesh",),
    "28": ("Uttar Pradesh",),
    "30": ("Rajasthan",),
    "31": ("Rajasthan",),
    "32": ("Rajasthan",),
    "33": ("Rajasthan",),
    "34": ("Rajasthan",),
    "36": ("Gujarat", "Dadra and Nagar Haveli and Daman and Diu"),
    "37": ("Gujarat",),
    "38": ("Gujarat",),
    "39": ("Gujarat", "Dadra and Nagar Haveli and Daman and Diu"),
    "40": ("Maharashtra", "Goa"),
    "41": ("Maharashtra",),
    "42": ("Maharashtra",),
    "43": ("Maharashtra",),
    "44": ("Maharashtra",),
    "45": ("Madhya Pradesh",),
    "46": ("Madhya Pradesh",),
    "47": ("Madhya Pradesh",),
    "48": ("Madhya Pradesh",),
    "49": ("Chhattisgarh",),
    "50": ("Telangana",),
    "51": ("Andhra Pradesh",),
    "52": ("Andhra Pradesh",),
    "53": ("Andhra Pradesh", "Puducherry"),
    "56": ("Karnataka",),
    "57": ("Karnataka",),
    "58": ("Karnataka",),
    "59": ("Karnataka",),
    "60": ("Tamil Nadu", "Puducherry"),
    "61": ("Tamil Nadu",),
    "62": ("Tamil Nadu",),
    "63": ("Tamil Nadu",),
    "64": ("Tamil Nadu",),
    "67": ("Kerala", "Puducherry"),
    "68": ("Kerala", "Lakshadweep"),
    "69": ("Kerala",),
    "70": ("West Bengal",),
    "71": ("West Bengal",),
    "72": ("West Bengal",),
    "73": ("West Bengal", "Sikkim"),
    "74": ("West Bengal", "Andaman and Nicobar Islands"),
    "75": ("Odisha",),
    "76": ("Odisha",),
    "77": ("Odisha",),
    "78": ("Assam",),
    "79": (
        "Arunachal Pradesh",
        "Manipur",
        "Meghalaya",
        "Mizoram",
        "Nagaland",
        "Tripura",
    ),
    "80": ("Bihar",),
    "81": ("Bihar", "Jharkhand"),
    "82": ("Bihar", "Jharkhand"),
    "83": ("Jharkhand",),
    "84": ("Bihar",),
    "85": ("Bihar",),
}

def likely_states(pincode: str) -> list[str]:
    """The states a pincode probably belongs to, most likely first. A suggestion only."""
    if not is_pincode(pincode):
        return []
    # 605 is Puducherry town and its neighbours in Villupuram, so either is
    # likely; Puducherry goes first because it is the one people forget.
    if pincode.startswith("605"):
        return ["Puducherry", "Tamil Nadu"]
    return list(_CIRCLES.get(pincode[:2], ()))


def lookup(pincode: str) -> dict:
    """Everything the address form can say about a pincode before it is saved."""
    pincode = pincode.strip()
    valid = is_pincode(pincode)
    return {
        "pincode": pincode,
        "valid": valid,
        "likely_states": likely_states(pincode) if valid else [],
        "delivery": delivery_for_pincode(pincode) if valid else None,
    }
