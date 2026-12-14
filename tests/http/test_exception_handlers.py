import http
import logging
import sqlite3

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from tabbit.asgi import setup_app
from tabbit.testing import http_client


@pytest.mark.asyncio
async def test_missing_page_returns_html() -> None:
    """A page that does not exist returns a 404 page.

    People read this one, so JSON would be no help to them.
    """
    async with http_client() as client:
        response = await client.get("/nonexistent")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert "Page Not Found" in response.text


@pytest.mark.asyncio
async def test_missing_api_resource_returns_json() -> None:
    """A missing resource in the API returns JSON that says what is missing.

    API clients cannot parse the page that people are shown.
    """
    async with http_client() as client:
        response = await client.get("/api/v1/team/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Team not found."}


@pytest.mark.asyncio
async def test_unsupported_method_is_not_reported_as_missing_page() -> None:
    """Using the wrong method on a page that exists returns 405, not the 404 page.

    Saying that the page is missing, or that Tabbit is broken, would hide the
    mistake in the request.
    """
    async with http_client() as client:
        response = await client.put("/")

    assert response.status_code == http.HTTPStatus.METHOD_NOT_ALLOWED
    assert "Page Not Found" not in response.text


@pytest.mark.asyncio
async def test_unrecognized_violation_is_server_error() -> None:
    """A violation that the user cannot resolve is not reported as a conflict.

    Input is validated before it is stored, so a missing value is a bug in
    Tabbit and blaming the request would hide it.
    """
    violation = sqlite3.IntegrityError("NOT NULL constraint failed: team.name")
    violation.sqlite_errorcode = sqlite3.SQLITE_CONSTRAINT_NOTNULL
    app = setup_app()

    @app.get("/api/v1/broken")
    async def broken() -> None:
        raise IntegrityError(statement=None, params=None, orig=violation)

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/broken")

    assert response.status_code == http.HTTPStatus.INTERNAL_SERVER_ERROR


@pytest.mark.asyncio
async def test_conflict_is_not_logged_as_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A conflict is not logged as a warning.

    Reusing a name is an everyday mistake, and a warning would suggest to a
    tab director that something is wrong with Tabbit.
    """
    tournament = {"name": "Test Tournament", "abbreviation": "TT"}
    async with http_client() as client:
        await client.post("/api/v1/tournaments/create", json=tournament)
        response = await client.post("/api/v1/tournaments/create", json=tournament)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
