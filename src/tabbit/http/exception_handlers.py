import http
import logging
import sqlite3

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from tabbit.http.api.problems import AlreadyExists
from tabbit.http.api.problems import InvalidInput
from tabbit.http.api.problems import InvalidRequest
from tabbit.http.api.problems import MissingOrInUse
from tabbit.http.api.problems import Problem
from tabbit.http.api.problems import ProblemResponse
from tabbit.http.api.problems import RefusalError
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)


async def http_error_handler(request: Request, exc: HTTPException) -> Response:
    """Respond with a page, or with problem details under the API."""
    if _is_for_api(request):
        problem = Problem(
            title=http.HTTPStatus(exc.status_code).phrase,
            status=exc.status_code,
            detail=exc.detail,
        )
        return ProblemResponse(problem, exc.headers)

    match exc.status_code:
        case http.HTTPStatus.NOT_FOUND:
            heading = "Page not found"
            message = "The page you're looking for doesn't exist."
        case http.HTTPStatus.CONFLICT:
            heading = "Nothing was changed"
            message = (
                "The tournament has changed since you opened the last page. "
                "Go back, reload it, and try again."
            )
        case _:
            heading = "Tabbit could not do that"
            message = exc.detail
    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={"heading": heading, "message": message},
        status_code=exc.status_code,
        headers=exc.headers,
    )


async def validation_error_handler(
    request: Request,
    exc: RequestValidationError,
) -> Response:
    """Respond with a page, or with problem details under the API."""
    if _is_for_api(request):
        errors = [
            InvalidInput(loc=error["loc"], msg=error["msg"], type=error["type"])
            for error in exc.errors()
        ]
        return ProblemResponse(InvalidRequest(errors=errors))

    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context={
            "heading": "Check the form",
            "message": (
                "Nothing was saved, because something was left out or is not allowed. "
                "Go back to the form and try again."
            ),
        },
        status_code=http.HTTPStatus.UNPROCESSABLE_CONTENT,
    )


async def refusal_handler(_request: Request, exc: RefusalError) -> Response:
    """Respond with the problem details of a request that the API refused."""
    return ProblemResponse(exc.refusal)


async def integrity_error_handler(request: Request, exc: IntegrityError) -> Response:
    """Explain a constraint violation that the user can resolve.

    Raises:
        IntegrityError: If the violation is not a recognized one, which makes
            it a bug rather than a conflict.
    """
    match exc.orig:
        case sqlite3.IntegrityError(
            sqlite_errorcode=sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY,
        ):
            refusal = MissingOrInUse()
        case sqlite3.IntegrityError(
            sqlite_errorcode=sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY
            | sqlite3.SQLITE_CONSTRAINT_UNIQUE,
        ):
            refusal = AlreadyExists()
        case _:
            raise exc

    logger.info("Constraint violation.", extra={"violation": exc.orig})
    if _is_for_api(request):
        return ProblemResponse(refusal)

    return await http_error_handler(request, HTTPException(refusal.status))


def _is_for_api(request: Request) -> bool:
    return request.url.path.startswith(f"{request.base_url.path}api/")
