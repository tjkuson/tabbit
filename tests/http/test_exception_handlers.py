import http

from fastapi.testclient import TestClient

from tabbit.asgi import setup_app
from tabbit.testing import http_client


def test_missing_page_returns_html() -> None:
    """A page that does not exist returns the HTML 404 page."""
    with http_client() as client:
        response = client.get("/nonexistent")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert "Page not found" in response.text


def test_incomplete_form_returns_html() -> None:
    """A name made only of spaces is refused with a page, not JSON."""
    with http_client() as client:
        response = client.post(
            "/",
            data={
                "name": " ",
                "slug": "manchesteriv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Check the form" in response.text


def test_api_returns_json_behind_a_path_prefix() -> None:
    """The API is still recognised when Tabbit does not have a domain to itself."""
    client = TestClient(setup_app(), root_path="/debate")
    response = client.get("/debate/api/v1/nonexistent")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Not Found",
    }


def test_api_says_which_method_a_path_takes() -> None:
    """Refusing a method keeps the header that names the one that would work."""
    with http_client() as client:
        response = client.post("/api/v1/tournaments/1/conflicts")

    assert response.status_code == http.HTTPStatus.METHOD_NOT_ALLOWED
    assert response.headers["allow"] == http.HTTPMethod.GET
