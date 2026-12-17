import http

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from tabbit.asgi import setup_app
from tabbit.database.models import Tournament
from tabbit.database.session import SessionDep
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
            data={"name": " ", "slug": "manchesteriv", "rounds": 1},
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Check the form" in response.text


def test_api_returns_json_behind_a_path_prefix() -> None:
    """The API is still recognized when Tabbit does not have a domain to itself."""
    client = TestClient(setup_app(), root_path="/debate")
    response = client.get("/debate/api/v1/nonexistent")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Not Found"}


def test_unrecognized_violation_is_not_a_conflict() -> None:
    """Input is checked before it is stored, so any other violation is a bug."""
    with http_client() as client:
        assert isinstance(client.app, FastAPI)

        @client.app.post("/api/v1/broken")
        async def skip_the_checks(session: SessionDep) -> None:
            session.add(Tournament(name="Zagreb Open", slug="zagreb open"))

        with pytest.raises(IntegrityError):
            client.post("/api/v1/broken")
