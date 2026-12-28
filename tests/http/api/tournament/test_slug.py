import http

import pytest

from tabbit.testing import http_client


def test_tournament_is_found_by_its_slug() -> None:
    """A slug leads to its own tournament, and an unused one to none."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        found = client.get("/api/v1/tournaments", params={"slug": "zagrebopen"})
        missing = client.get("/api/v1/tournaments", params={"slug": "oxfordiv"})

    assert [tournament["name"] for tournament in found.json()] == ["Zagreb Open"]
    assert missing.json() == []


def test_tournament_can_keep_its_slug() -> None:
    """A form can send every field, including a slug that has not changed."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Open",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        response = client.patch(
            "/api/v1/tournaments/1",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )

    assert response.status_code == http.HTTPStatus.OK


@pytest.mark.parametrize("slug", ["", "zagreb-open", "ZagrebOpen", "poznańopen"])
def test_slug_is_plain_letters_and_digits(slug: str) -> None:
    """A slug can be typed on any keyboard, and is never escaped in a link."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": slug,
                "regulations": {"format": "british_parliamentary"},
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "slug"]
