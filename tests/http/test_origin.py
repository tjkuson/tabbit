import http

import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize("origin", ["https://attacker.example", "https://testserver"])
def test_other_website_cannot_make_changes(origin: str) -> None:
    """A request from another website's page is refused, and changes nothing.

    Tabbit has no login, so any page open in the same browser could otherwise
    change a tournament. The same host over another scheme is another website.
    """
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            headers={"Origin": origin},
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        tournaments = client.get("/api/v1/tournaments/").json()

    assert response.status_code == http.HTTPStatus.FORBIDDEN
    assert tournaments == []


def test_own_pages_can_make_changes() -> None:
    """A request from one of Tabbit's own pages is accepted."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            headers={"Origin": str(client.base_url)},
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )

    assert response.status_code == http.HTTPStatus.OK
