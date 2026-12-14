import http
import logging
import sqlite3

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)


async def not_found_handler(request: Request, exc: HTTPException) -> Response:
    """Respond with a page, or with JSON under the API."""
    if request.url.path.startswith("/api/"):
        return await http_exception_handler(request, exc)

    return templates.TemplateResponse(
        request=request,
        name="404.html",
        status_code=exc.status_code,
    )


async def integrity_error_handler(
    _request: Request,
    exc: IntegrityError,
) -> JSONResponse:
    """Explain a constraint violation that the user can resolve.

    Raises:
        IntegrityError: If the violation is not a recognized one, which makes
            it a bug rather than a conflict.
    """
    match exc.orig:
        case sqlite3.IntegrityError(
            sqlite_errorcode=sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY,
        ):
            detail = "A related resource is missing or in use"
        case sqlite3.IntegrityError(
            sqlite_errorcode=sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY
            | sqlite3.SQLITE_CONSTRAINT_UNIQUE,
        ):
            detail = "Resource already exists"
        case _:
            raise exc

    logger.info("Constraint violation.", extra={"violation": exc.orig})
    return JSONResponse(
        status_code=http.HTTPStatus.CONFLICT,
        content={"detail": detail},
    )
