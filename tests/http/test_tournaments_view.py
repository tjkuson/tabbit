import http
from typing import Final

from fastapi.testclient import TestClient

from tabbit.testing import http_client

NAME: Final = "World Universities Debating Championships 2026"
ABBREVIATION: Final = "WUDC 2026"


def _create_tournament(
    client: TestClient,
    name: str,
    slug: str,
    abbreviation: str | None = None,
) -> int:
    response = client.post(
        "/api/v1/tournaments/create",
        json={
            "name": name,
            "slug": slug,
            "abbreviation": abbreviation,
        },
    )
    tournament_id = response.json()["id"]
    assert isinstance(tournament_id, int)
    return tournament_id


def test_tournaments_view_returns_html() -> None:
    """The root route returns an HTML page."""
    with http_client() as client:
        response = client.get("/")
    assert response.status_code == http.HTTPStatus.OK
    assert "text/html" in response.headers["content-type"]


def test_tournaments_view_empty_state() -> None:
    """The root route displays properly when no tournaments exist."""
    with http_client() as client:
        response = client.get("/")
    assert response.status_code == http.HTTPStatus.OK
    assert "Tournaments" in response.text
    # Should still show table structure even when empty
    assert "<table" in response.text


def test_tournaments_view_shows_tournament_data() -> None:
    """The root route displays tournament data in the table."""
    with http_client() as client:
        # Create a tournament
        _create_tournament(client, NAME, "wudc2026", ABBREVIATION)

        response = client.get("/")
    assert response.status_code == http.HTTPStatus.OK

    # Check that the tournament data appears in the response
    assert NAME in response.text
    assert ABBREVIATION in response.text


def test_tournaments_view_shows_multiple_tournaments() -> None:
    """The root route displays multiple tournaments."""
    with http_client() as client:
        # Create multiple tournaments
        _create_tournament(client, "Oxford IV 2026", "oxfordiv2026", "Ox IV")
        _create_tournament(client, "Cambridge IV 2026", "cambridgeiv2026", "Cam IV")
        _create_tournament(client, "LSE Open 2026", "lseopen2026")

        response = client.get("/")
    assert response.status_code == http.HTTPStatus.OK

    # Check all tournaments appear
    assert "Oxford IV 2026" in response.text
    assert "Ox IV" in response.text
    assert "Cambridge IV 2026" in response.text
    assert "Cam IV" in response.text
    assert "LSE Open 2026" in response.text


def test_tournaments_view_shows_tournament_id() -> None:
    """The root route displays tournament IDs."""
    with http_client() as client:
        tournament_id = _create_tournament(client, NAME, "wudc2026", ABBREVIATION)

        response = client.get("/")
    assert response.status_code == http.HTTPStatus.OK

    # Check that the ID appears in the response
    assert str(tournament_id) in response.text
