import http
import logging
import sqlite3

import httpx
import pytest
from sqlalchemy.exc import IntegrityError

from tabbit.asgi import setup_app
from tabbit.testing import http_client


@pytest.mark.asyncio
async def test_non_api_route_returns_html_404() -> None:
    """Non-API routes return HTML 404 page."""
    async with http_client() as client:
        response = await client.get("/nonexistent")
        assert response.status_code == http.HTTPStatus.NOT_FOUND
        assert "text/html" in response.headers["content-type"]
        assert "404 - Page Not Found" in response.text
        assert "doesn't exist" in response.text


@pytest.mark.asyncio
async def test_api_route_returns_json_404() -> None:
    """API routes return JSON 404 responses."""
    async with http_client() as client:
        response = await client.get("/api/v1/nonexistent")
        assert response.status_code == http.HTTPStatus.NOT_FOUND
        assert "application/json" in response.headers["content-type"]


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
    app = setup_app()

    @app.get("/api/v1/broken")
    async def broken() -> None:
        raise IntegrityError(
            statement=None,
            params=None,
            orig=sqlite3.IntegrityError("NOT NULL constraint failed: team.name"),
        )

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/broken")

    assert response.status_code == http.HTTPStatus.INTERNAL_SERVER_ERROR


@pytest.mark.asyncio
async def test_conflict_is_not_logged_as_a_problem(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Conflicts stay out of the warnings that are shown in the terminal.

    Reusing a name is an everyday mistake, and a tab director should not see
    a traceback for it.
    """
    tournament = {"name": "Test Tournament", "abbreviation": "TT"}
    async with http_client() as client:
        await client.post("/api/v1/tournaments/create", json=tournament)
        response = await client.post("/api/v1/tournaments/create", json=tournament)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
