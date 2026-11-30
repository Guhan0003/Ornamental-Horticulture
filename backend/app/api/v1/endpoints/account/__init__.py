"""
Customer routes, under /api/v1/account. Registered only with ACCOUNTS_ENABLED.

Each part has its own file so they can be worked on separately:
auth.py (signing in, codes, sessions), me.py (the profile, consent, deleting the
account), addresses.py, cart.py and wishlist.py.
"""

from fastapi import APIRouter

from app.api.v1.endpoints.account import addresses, auth, cart, me, wishlist

router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["account: sign in"])
router.include_router(me.router, prefix="/me", tags=["account: profile"])
router.include_router(addresses.router, prefix="/addresses", tags=["account: addresses"])
router.include_router(cart.router, prefix="/cart", tags=["account: cart"])
router.include_router(wishlist.router, prefix="/wishlist", tags=["account: wishlist"])
