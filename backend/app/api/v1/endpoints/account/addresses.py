from fastapi import APIRouter, Depends, Response, status

from app.api.deps import CurrentCustomer, DbSession
from app.schemas.address import AddressCreate, AddressRead, AddressUpdate, PincodeLookup
from app.services.accounts import addresses, pincode

_NO_STORE = {"Cache-Control": "private, no-store"}


def _private(response: Response) -> None:
    # Someone's home address: no cache between them and the shop may keep a copy.
    response.headers.update(_NO_STORE)


router = APIRouter(dependencies=[Depends(_private)])


@router.get("", response_model=list[AddressRead])
def list_addresses(db: DbSession, user: CurrentCustomer):
    """Their saved addresses, the default first and then the newest."""
    return [addresses.to_read(address) for address in addresses.list_live(db, user)]


@router.post("", response_model=AddressRead, status_code=status.HTTP_201_CREATED)
def create_address(data: AddressCreate, db: DbSession, user: CurrentCustomer):
    """Save an address. The first one becomes the default."""
    return addresses.to_read(addresses.create(db, user, data))


@router.get("/pincode/{pin}", response_model=PincodeLookup)
def lookup_pincode(pin: str, user: CurrentCustomer):
    """
    What the address form can say while a pincode is being typed: whether it is
    one, the states it probably belongs to, and the delivery window. A suggestion,
    never a refusal; the state the customer chooses is the one that is saved.
    """
    return pincode.lookup(pin)


@router.patch("/{address_id}", response_model=AddressRead)
def update_address(
    address_id: int, data: AddressUpdate, db: DbSession, user: CurrentCustomer
):
    return addresses.to_read(addresses.edit(db, user, address_id, data))


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(address_id: int, db: DbSession, user: CurrentCustomer):
    """Remove it from the list. Past orders keep their own copy of it."""
    addresses.soft_delete(db, user, address_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=_NO_STORE)


@router.post("/{address_id}/default", response_model=AddressRead)
def make_default(address_id: int, db: DbSession, user: CurrentCustomer):
    """Make this the one checkout offers first."""
    return addresses.to_read(addresses.set_default(db, user, address_id))
