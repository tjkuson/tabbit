import http

from fastapi import HTTPException
from fastapi import Request


async def require_same_origin(request: Request) -> None:
    """Refuse a request that came from another website's page.

    Tabbit has no login, so any page open in the same browser could otherwise
    change a tournament. A browser names the page's website in the `Origin`
    header. A request without one is accepted, so that other programs can use the
    API.
    """
    origin = request.headers.get("origin")
    own_origin = f"{request.url.scheme}://{request.url.netloc}"
    if origin is not None and origin != own_origin:
        raise HTTPException(
            http.HTTPStatus.FORBIDDEN,
            "Other websites cannot use Tabbit.",
        )
