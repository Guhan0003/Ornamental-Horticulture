from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.deps import CurrentCustomer, DbSession
from app.schemas.account_profile import (
    AccountDelete,
    ConsentAccept,
    ConsentState,
    ProfileRead,
    ProfileUpdate,
)
from app.services.accounts import deletion, profile
from app.services.login_guard import client_key

_NO_STORE = {"Cache-Control": "private, no-store"}


def _private(response: Response) -> None:
    # One person's details, so no cache between them and the shop may keep a copy.
    response.headers.update(_NO_STORE)


router = APIRouter(dependencies=[Depends(_private)])


@router.get("", response_model=ProfileRead)
def read_profile(db: DbSession, user: CurrentCustomer):
    """
    The account page's header, and what checkout reads to know what to ask for:
    `missing` lists what a first order still needs, and `consent_required` says
    the terms changed since they last agreed.
    """
    return profile.read(db, user)


@router.patch("", response_model=ProfileRead)
def update_profile(data: ProfileUpdate, db: DbSession, user: CurrentCustomer):
    """
    Name and the marketing choice only. A new email or phone has to be proved with
    a code first, through /account/auth/verify/*, so it is refused here.
    """
    return profile.update(db, user, data)


@router.get("/consents", response_model=ConsentState)
def read_consents(db: DbSession, user: CurrentCustomer):
    """What they agreed to and when, newest first, and whether they must agree again."""
    return profile.consent_state(db, user)


@router.post("/consents", response_model=ConsentState)
def accept_consents(
    data: ConsentAccept, request: Request, db: DbSession, user: CurrentCustomer
):
    """Agree to the current terms and privacy policy."""
    return profile.accept_consent(db, user, ip=client_key(request))


@router.get("/export")
def export_data(db: DbSession, user: CurrentCustomer):
    """
    Everything held about them, as a file to download. Their right under the DPDP
    Act; nothing in it would let anyone sign in as them.
    """
    return JSONResponse(
        jsonable_encoder(profile.export(db, user)),
        headers={
            **_NO_STORE,
            "Content-Disposition": 'attachment; filename="stomatalworld-my-data.json"',
        },
    )


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(db: DbSession, user: CurrentCustomer, data: AccountDelete | None = None):
    """
    Delete the account for good. The customer types DELETE to confirm, so a
    mistaken tap, or a request sent without it, does nothing. Their sign-in stops
    working at once.
    """
    if data is None or data.confirm != "DELETE":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Type DELETE to confirm that you want your account deleted",
        )
    deletion.delete_account(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers=_NO_STORE)
