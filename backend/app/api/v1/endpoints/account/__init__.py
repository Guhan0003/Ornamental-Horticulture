"""
Customer routes, under /api/v1/account.

Each part has its own file so they can be worked on separately:
auth.py (signing in, codes, sessions), me.py (the profile, consent, deleting the
account), addresses.py, cart.py, wishlist.py, orders.py (checkout and the
customer's orders), and reviews.py.
"""

from fastapi import APIRouter

from app.api.v1.endpoints.account import addresses, auth, cart, me, orders, reviews, wishlist

router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["account: sign in"])
router.include_router(me.router, prefix="/me", tags=["account: profile"])
router.include_router(addresses.router, prefix="/addresses", tags=["account: addresses"])
router.include_router(cart.router, prefix="/cart", tags=["account: cart"])
router.include_router(wishlist.router, prefix="/wishlist", tags=["account: wishlist"])
router.include_router(orders.checkout_router, prefix="/checkout", tags=["account: orders"])
router.include_router(orders.router, prefix="/orders", tags=["account: orders"])
router.include_router(reviews.router, prefix="/reviews", tags=["account: reviews"])
