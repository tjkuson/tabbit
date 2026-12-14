import http
import logging
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from tabbit.asgi import setup_app
from tabbit.testing import http_client


def test_missing_page_returns_html() -> None:
    """A page that does not exist returns the HTML 404 page."""
    with http_client() as client:
        response = client.get("/nonexistent")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert "Page Not Found" in response.text


def test_missing_api_resource_returns_json() -> None:
    """A missing resource in the API returns JSON that says what is missing."""
    with http_client() as client:
        response = client.get("/api/v1/team/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Team not found."}


def test_unsupported_method_is_not_reported_as_missing_page() -> None:
    """Using the wrong method on a page that exists returns 405, not the 404 page."""
    with http_client() as client:
        response = client.put("/")

    assert response.status_code == http.HTTPStatus.METHOD_NOT_ALLOWED
    assert "Page Not Found" not in response.text


def test_unrecognized_violation_is_server_error() -> None:
    """A violation that the user cannot resolve is not reported as a conflict.

    Input is validated before it is stored, so a missing value is a bug in
    Tabbit.
    """
    violation = sqlite3.IntegrityError("NOT NULL constraint failed: team.name")
    violation.sqlite_errorcode = sqlite3.SQLITE_CONSTRAINT_NOTNULL
    app = setup_app()

    @app.get("/api/v1/broken")
    async def broken() -> None:
        raise IntegrityError(statement=None, params=None, orig=violation)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/broken")

    assert response.status_code == http.HTTPStatus.INTERNAL_SERVER_ERROR


def test_conflict_is_not_logged_as_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A conflict is not logged as a warning.

    Reusing a name is an everyday mistake, not a problem with Tabbit.
    """
    tournament = {"name": "Test Tournament", "abbreviation": "TT"}
    with http_client() as client:
        client.post("/api/v1/tournaments/create", json=tournament)
        response = client.post("/api/v1/tournaments/create", json=tournament)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
