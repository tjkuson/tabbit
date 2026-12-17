import http

from pydantic import BaseModel

# https://fastapi.tiangolo.com/advanced/additional-responses/
type APIRouterResponses = dict[str | int, dict[str, object]]


class ErrorResponse(BaseModel):
    detail: str


def not_found_response(name: str) -> APIRouterResponses:
    title = name.capitalize()
    return {
        http.HTTPStatus.NOT_FOUND: {
            "model": ErrorResponse,
            "description": f"{title} not found.",
        },
    }


def conflict_response(description: str) -> APIRouterResponses:
    return {
        http.HTTPStatus.CONFLICT: {
            "model": ErrorResponse,
            "description": description,
        },
    }
