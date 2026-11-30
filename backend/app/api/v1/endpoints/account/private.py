"""
Answers that are one person's, so that no cache between them and the shop keeps a copy.
"""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

NO_STORE = {"Cache-Control": "private, no-store"}


class PrivateRoute(APIRoute):
    """
    Sends `Cache-Control: private, no-store` on every answer: successes and
    refusals alike, including a 401 for a token that has run out and a 404 or 409
    from the rules, which a dependency setting the header on the injected
    response would miss.

        router = APIRouter(route_class=PrivateRoute)
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def private_handler(request: Request) -> Response:
            try:
                response = await handler(request)
            except HTTPException as refusal:
                refusal.headers = {**(refusal.headers or {}), **NO_STORE}
                raise
            response.headers.update(NO_STORE)
            return response

        return private_handler
