import http

from tabbit.http.api.problems import APIRouterResponses


def created_response() -> APIRouterResponses:
    """Describe the `Location` header of an operation that adds to a collection."""
    location = {
        "description": "The address of what was created.",
        "schema": {"type": "string", "format": "uri"},
        "required": True,
    }
    return {http.HTTPStatus.CREATED: {"headers": {"Location": location}}}
