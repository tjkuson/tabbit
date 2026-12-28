import http

from tabbit.testing import http_client


def test_own_pages_can_make_changes() -> None:
    """A request from one of Tabbit's own pages is accepted."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments",
            headers={"Origin": str(client.base_url)},
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )

    assert response.status_code == http.HTTPStatus.CREATED


def test_other_website_cannot_make_changes() -> None:
    """With no login, any page open in the same browser could otherwise make changes."""
    with http_client() as client:
        response = client.post(
            "/",
            headers={"Origin": "https://attacker.example"},
            data={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "format": "british_parliamentary",
            },
        )
        tournaments = client.get("/api/v1/tournaments").json()

    assert response.status_code == http.HTTPStatus.FORBIDDEN
    assert "Other websites cannot use Tabbit" in response.text
    assert tournaments == []
