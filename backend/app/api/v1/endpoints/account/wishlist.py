"""The signed-in customer's saved plants, under /api/v1/account/wishlist."""

from fastapi import APIRouter, Response, status

from app.api.deps import CurrentCustomer, DbSession
from app.api.v1.endpoints.account.private import PrivateRoute
from app.schemas.cart import WishlistItemRead
from app.services import wishlist

router = APIRouter(route_class=PrivateRoute)


@router.get("", response_model=list[WishlistItemRead])
def list_saved(db: DbSession, user: CurrentCustomer):
    """Newest first, each with the plant's price and availability now."""
    return wishlist.list_saved(db, user)


@router.put("/{slug}", response_model=WishlistItemRead)
def save_plant(slug: str, db: DbSession, user: CurrentCustomer):
    """Save a plant, up to 100. Saving it again changes nothing."""
    return wishlist.save(db, user, slug)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def unsave_plant(slug: str, db: DbSession, user: CurrentCustomer):
    """Take it off the list. Not on it is not an error."""
    wishlist.unsave(db, user, slug)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
