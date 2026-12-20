import http

import pytest

from tabbit.testing import http_client


def test_name_cannot_be_blank() -> None:
    """A name needs at least one visible character."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments",
            json={"name": "   ", "slug": "manchesteriv"},
        )

    problem = response.json()
    [error] = problem["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert response.headers["content-type"] == "application/problem+json"
    assert problem["type"] == "/problems/invalid-request"
    assert error["loc"] == ["body", "name"]


def test_spaces_around_a_name_are_removed() -> None:
    """Names that only differ by the spaces around them are the same."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": " Manchester IV ", "slug": "manchesteriv"},
        )
        tournament = client.get("/api/v1/tournaments/1").json()

    assert tournament["name"] == "Manchester IV"


def test_name_cannot_be_cleared() -> None:
    """Only a field that can be left empty accepts null."""
    with http_client() as client:
        response = client.patch("/api/v1/tournaments/1", json={"name": None})

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "name"]


@pytest.mark.parametrize(
    ("field", "value"),
    [("limit", -1), ("offset", -1), ("limit", 2**63), ("offset", 2**63)],
)
def test_page_must_be_in_range(field: str, value: int) -> None:
    """SQLite cannot store 2**63, and treats a negative limit as no limit."""
    with http_client() as client:
        response = client.get("/api/v1/teams", params={field: value})

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["query", field]


def test_id_too_large_for_the_database_is_rejected() -> None:
    """SQLite cannot store integers of more than 64 bits."""
    with http_client() as client:
        in_path = client.get(f"/api/v1/teams/{2**63}")
        in_query = client.get("/api/v1/teams", params={"tournament_id": 2**63})
        in_body = client.post(
            "/api/v1/teams",
            json={"name": "Zagreb A", "tournament_id": 2**63},
        )

    assert [
        response.json()["errors"][0]["loc"] for response in (in_path, in_query, in_body)
    ] == [
        ["path", "team_id"],
        ["query", "tournament_id"],
        ["body", "tournament_id"],
    ]


def test_true_is_not_an_id() -> None:
    """Python treats true as 1, which could be the ID of a real tournament."""
    with http_client() as client:
        response = client.post(
            "/api/v1/teams",
            json={"name": "Zagreb A", "tournament_id": True},
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "tournament_id"]


def test_misspelled_field_is_rejected() -> None:
    """Ignoring the field would make the update appear to work."""
    with http_client() as client:
        response = client.patch("/api/v1/tournaments/1", json={"nme": "Zagreb Open"})

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "nme"]


def test_misspelled_filter_is_rejected() -> None:
    """Ignoring the filter would list teams from every tournament."""
    with http_client() as client:
        response = client.get("/api/v1/teams", params={"tournment_id": 1})

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["query", "tournment_id"]
