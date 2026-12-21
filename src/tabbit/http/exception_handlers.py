import http

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from tabbit.http.api.problems import InvalidInput
from tabbit.http.api.problems import InvalidRequest
from tabbit.http.api.problems import Problem
from tabbit.http.api.problems import ProblemResponse
from tabbit.http.api.problems import RefusalError
from tabbit.http.views.templating import templates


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


def _is_for_api(request: Request) -> bool:
    return request.url.path.startswith(f"{request.base_url.path}api/")
