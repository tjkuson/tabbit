import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_category(
    client: TestClient,
    name: str,
    *,
    tournament_id: int,
    sequence: int,
) -> None:
    """Add a category of four teams that every team can break in."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": name,
            "tournament_id": tournament_id,
            "sequence": sequence,
            "size": 4,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def _make_break(client: TestClient) -> None:
    """Add a tournament with no rounds, whose four teams break in order of their IDs."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in (1, 2, 3, 4):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
    _add_category(client, "Open", tournament_id=1, sequence=1)
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
    ).raise_for_status()


def test_categories_are_listed_in_the_order_that_their_breaks_are_made() -> None:
    """Categories do not have to be created in that order."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        _add_category(client, "ESL", tournament_id=1, sequence=2)
        _add_category(client, "Open", tournament_id=1, sequence=1)
        categories = client.get(
            "/api/v1/break-categories", params={"tournament_id": 1}
        ).json()

    assert [category["name"] for category in categories] == ["Open", "ESL"]


def test_category_cannot_take_the_sequence_of_another() -> None:
    """Two breaks cannot be made at the same time, when one is created or later."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        _add_category(client, "Open", tournament_id=1, sequence=1)
        _add_category(client, "ESL", tournament_id=1, sequence=2)
        created = client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": 1,
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
            },
        )
        changed = client.patch("/api/v1/break-categories/2", json={"sequence": 1})

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert changed.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == "/problems/sequence-taken"
    assert changed.json()["type"] == "/problems/sequence-taken"


def test_each_tournament_can_have_an_open_break() -> None:
    """A name and a sequence only have to be unique in their own tournament."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "open",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        _add_category(client, "Open", tournament_id=1, sequence=1)
        response = client.post(
            "/api/v1/break-categories",
            json={
                "name": "Open",
                "tournament_id": 2,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
            },
        )

    assert response.status_code == http.HTTPStatus.CREATED


def test_rule_cannot_have_a_tag_of_another_tournament() -> None:
    """The tags that were not found are named, when a rule is created or changed."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "open",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/tags", json={"name": "ESL", "tournament_id": 2})
        _add_category(client, "Open", tournament_id=1, sequence=1)
        rule = {"type": "tag_rule", "speakers": "every", "tag_ids": [1]}
        created = client.post(
            "/api/v1/break-categories",
            json={
                "name": "ESL",
                "tournament_id": 1,
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligibility": rule,
            },
        )
        changed = client.patch("/api/v1/break-categories/1", json={"eligibility": rule})

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert changed.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == "/problems/tags-not-found"
    assert changed.json()["type"] == "/problems/tags-not-found"
    assert created.json()["tag_ids"] == [1]


def test_break_cannot_be_of_twenty_teams() -> None:
    """Neither the WUDC nor the EUDC rules say who would meet in its first round."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        _add_category(client, "Open", tournament_id=1, sequence=1)
        created = client.post(
            "/api/v1/break-categories",
            json={
                "name": "ESL",
                "tournament_id": 1,
                "sequence": 2,
                "size": 20,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
            },
        )
        changed = client.patch("/api/v1/break-categories/1", json={"size": 20})

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert changed.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == "/problems/break-size-not-allowed"
    assert changed.json()["type"] == "/problems/break-size-not-allowed"


def test_rule_about_tags_needs_a_tag() -> None:
    """A rule without tags would let no team break."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        response = client.post(
            "/api/v1/break-categories",
            json={
                "name": "ESL",
                "tournament_id": 1,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "tag_rule", "speakers": "every", "tag_ids": []},
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "eligibility", "tag_rule", "tag_ids"]


def test_size_cannot_change_once_the_break_is_made() -> None:
    """The break would have too many teams, or too few."""
    with http_client() as client:
        _make_break(client)
        response = client.patch("/api/v1/break-categories/1", json={"size": 6})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-made"


def test_category_is_deleted_with_its_break() -> None:
    """Its teams no longer break, so they can be deleted too."""
    with http_client() as client:
        _make_break(client)
        category = client.delete("/api/v1/break-categories/1")
        team = client.delete("/api/v1/teams/1")

    assert category.status_code == http.HTTPStatus.NO_CONTENT
    assert team.status_code == http.HTTPStatus.NO_CONTENT


def test_category_cannot_be_deleted_once_it_has_debates() -> None:
    """Deleting it would leave debates that belong to no break."""
    with http_client() as client:
        _make_break(client)
        client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.delete("/api/v1/break-categories/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-drawn"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (http.HTTPMethod.GET, "/api/v1/break-categories/1/eligible-teams", None),
        (
            http.HTTPMethod.PUT,
            "/api/v1/break-categories/1/break",
            {"team_ids": [1, 2, 3, 4], "ties": []},
        ),
        (http.HTTPMethod.GET, "/api/v1/break-categories/1/break", None),
    ],
)
def test_missing_category_has_nothing_under_it(
    method: http.HTTPMethod,
    path: str,
    body: dict[str, list[int]] | None,
) -> None:
    """The teams and break of no category cannot be read or set."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/teams", json={"name": "Manchester A", "tournament_id": 1})
        response = client.request(method, path, json=body)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
