"""
Customer sign-in: signing up, passwords, one-time codes, Google, and the
sessions they open.

Thin on purpose: the rules live in app/services/accounts/. A sign-in answers with
a short access token in the body and the long refresh token in an HttpOnly
cookie, which only these routes ever receive.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentCustomer, DbSession
from app.models.customer import User
from app.schemas.account_auth import (
    AccountUser,
    CodeConfirm,
    CodeRequest,
    CodeSent,
    CodeSignIn,
    GoogleSignIn,
    PasswordReset,
    PasswordSignIn,
    SignedIn,
    SignInCodeRequest,
    SignUp,
)
from app.services.accounts import google, sessions, signin
from app.services.login_guard import client_key

router = APIRouter()

RefreshCookie = Annotated[str | None, Cookie(alias=sessions.COOKIE_NAME)]


@router.post("/google", response_model=SignedIn)
def sign_in_with_google(body: GoogleSignIn, request: Request, response: Response, db: DbSession):
    profile = google.verify_id_token(body.credential)
    user, is_new = signin.sign_in_with_google(
        db, profile, accept_terms=body.accept_terms, ip=client_key(request)
    )
    return _open_session(db, request, response, user, is_new)


@router.post("/otp/send", response_model=CodeSent, status_code=status.HTTP_202_ACCEPTED)
def send_sign_in_code(body: SignInCodeRequest, request: Request, db: DbSession):
    resend_after = signin.request_code(
        db,
        purpose=body.purpose,
        channel=body.channel,
        destination=body.destination,
        ip=client_key(request),
    )
    return CodeSent(resend_after=resend_after)


@router.post("/signup", response_model=SignedIn)
def sign_up(body: SignUp, request: Request, response: Response, db: DbSession):
    user = signin.sign_up(
        db,
        name=body.name,
        email=body.email,
        phone=body.phone,
        password=body.password,
        email_code=body.email_code,
        phone_code=body.phone_code,
        accept_terms=body.accept_terms,
        ip=client_key(request),
    )
    return _open_session(db, request, response, user, is_new=True)


@router.post("/login", response_model=SignedIn)
def sign_in_with_password(
    body: PasswordSignIn, request: Request, response: Response, db: DbSession
):
    user = signin.sign_in_with_password(
        db, identifier=body.identifier, password=body.password, ip=client_key(request)
    )
    return _open_session(db, request, response, user, is_new=False)


@router.post("/otp/verify", response_model=SignedIn)
def sign_in_with_code(body: CodeSignIn, request: Request, response: Response, db: DbSession):
    user = signin.sign_in_with_code(
        db, channel=body.channel, destination=body.destination, code=body.code
    )
    return _open_session(db, request, response, user, is_new=False)


@router.post("/password/reset", response_model=SignedIn)
def reset_password(body: PasswordReset, request: Request, response: Response, db: DbSession):
    user = signin.reset_password(
        db,
        channel=body.channel,
        destination=body.destination,
        code=body.code,
        password=body.password,
    )
    return _open_session(db, request, response, user, is_new=False)


@router.post("/refresh", response_model=SignedIn)
def refresh(db: DbSession, sw_refresh: RefreshCookie = None):
    try:
        user, token = sessions.rotate(db, sw_refresh)
    except HTTPException as refused:
        # A cookie that no longer works is cleared, so the shop stops sending it.
        failed = JSONResponse({"detail": refused.detail}, status_code=refused.status_code)
        sessions.clear_cookie(failed)
        return failed

    access_token, expires_in = sessions.access_token_for(user)
    answer = JSONResponse(
        SignedIn(
            access_token=access_token, expires_in=expires_in, user=_account_user(user)
        ).model_dump()
    )
    sessions.set_cookie(answer, token)
    return answer


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(db: DbSession, sw_refresh: RefreshCookie = None):
    sessions.revoke(db, sw_refresh)
    answer = Response(status_code=status.HTTP_204_NO_CONTENT)
    sessions.clear_cookie(answer)
    return answer


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(customer: CurrentCustomer, db: DbSession):
    sessions.revoke_all(db, customer)
    answer = Response(status_code=status.HTTP_204_NO_CONTENT)
    sessions.clear_cookie(answer)
    return answer


@router.post("/verify/send", response_model=CodeSent, status_code=status.HTTP_202_ACCEPTED)
def send_verification_code(
    body: CodeRequest, request: Request, customer: CurrentCustomer, db: DbSession
):
    resend_after = signin.send_verification(
        db,
        customer,
        channel=body.channel,
        destination=body.destination,
        ip=client_key(request),
    )
    return CodeSent(resend_after=resend_after)


@router.post("/verify/confirm", response_model=AccountUser)
def confirm_verification_code(body: CodeConfirm, customer: CurrentCustomer, db: DbSession):
    user = signin.confirm_verification(
        db, customer, channel=body.channel, destination=body.destination, code=body.code
    )
    return _account_user(user)


def _open_session(
    db: DbSession, request: Request, response: Response, user: User, is_new: bool
) -> SignedIn:
    token = sessions.start(db, user, request)
    # One commit for the account, its consent, the used codes, a new password and
    # the session, so a failure part-way leaves none of them behind.
    db.commit()
    sessions.set_cookie(response, token)
    access_token, expires_in = sessions.access_token_for(user)
    return SignedIn(
        access_token=access_token, expires_in=expires_in, user=_account_user(user, is_new)
    )


def _account_user(user: User, is_new: bool = False) -> AccountUser:
    return AccountUser(
        public_id=user.public_id,
        name=user.name,
        email=user.email,
        phone=user.phone_e164,
        is_new=is_new,
    )
