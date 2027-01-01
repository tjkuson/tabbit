import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_category(client: TestClient) -> None:
    """Add a tournament with a category of four teams, and a room."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 4,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def _add_elimination_round(client: TestClient, name: str, *, sequence: int) -> None:
    client.post(
        "/api/v1/rounds",
        json={
            "name": name,
            "sequence": sequence,
            "tournament_id": 1,
            "kind": "elimination",
        },
    ).raise_for_status()


def test_rounds_of_a_category_are_given_in_the_order_that_they_are_held() -> None:
    """The first of them is the first round of the break, whenever it was created."""
    with http_client() as client:
        _add_category(client)
        _add_elimination_round(client, "Final", sequence=2)
        _add_elimination_round(client, "Semi-finals", sequence=1)
        response = client.patch(
            "/api/v1/break-categories/1",
            json={"round_ids": [1, 2]},
        )

    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["round_ids"] == [2, 1]


def test_choosing_rounds_again_replaces_the_ones_chosen_before() -> None:
    """A round that is left out is no longer one of the category's."""
    with http_client() as client:
        _add_category(client)
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1, 2]})
        client.patch("/api/v1/break-categories/1", json={"round_ids": [2]})
        saved = client.get("/api/v1/break-categories/1").json()

    assert saved["round_ids"] == [2]


def test_category_cannot_debate_in_a_preliminary_round() -> None:
    """The rounds that cannot be chosen are named."""
    with http_client() as client:
        _add_category(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = client.patch(
            "/api/v1/break-categories/1",
            json={"round_ids": [1]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/rounds-not-found"
    assert response.json()["round_ids"] == [1]


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        pytest.param(
            {"round_ids": [1, 3]},
            "/problems/rounds-not-found",
            id="missing-round",
        ),
        pytest.param({"round_ids": [1]}, "/problems/round-drawn", id="drawn-round"),
        pytest.param(
            {"excluded_team_ids": [5]},
            "/problems/teams-not-found",
            id="missing-team",
        ),
    ],
)
def test_category_is_not_created_without_its_rounds_and_teams(
    fields: dict[str, list[int]],
    problem: str,
) -> None:
    """Round 1 is the drawn final of the open break. There is no round 3 or team 5."""
    with http_client() as client:
        _add_category(client)
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _add_elimination_round(client, "Open final", sequence=1)
        _add_elimination_round(client, "Novice final", sequence=2)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        novice = {
            "name": "Novice",
            "tournament_id": 1,
            "sequence": 2,
            "size": 4,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        }
        response = client.post("/api/v1/break-categories", json=novice | fields)
        categories = client.get(
            "/api/v1/break-categories",
            params={"tournament_id": 1},
        ).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem
    assert [category["name"] for category in categories] == ["Open"]


def test_drawn_round_cannot_be_left_out_of_its_break() -> None:
    """Its debates would be left in a round that the category no longer has."""
    with http_client() as client:
        _add_category(client)
        for team_id in (1, 2, 3, 4):
            client.post(
                "/api/v1/teams",
                json={"name": f"Manchester {team_id}", "tournament_id": 1},
            )
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _add_elimination_round(client, "Final", sequence=1)
        _add_elimination_round(client, "Novice final", sequence=2)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.patch(
            "/api/v1/break-categories/1",
            json={"round_ids": [2]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-drawn"


def test_drawn_break_keeps_its_number_of_rounds() -> None:
    """A round after a final that is drawn could never be drawn, or deleted."""
    with http_client() as client:
        _add_category(client)
        for team_id in (1, 2, 3, 4):
            client.post(
                "/api/v1/teams",
                json={"name": f"Manchester {team_id}", "tournament_id": 1},
            )
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _add_elimination_round(client, "Final", sequence=1)
        _add_elimination_round(client, "Grand final", sequence=2)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.patch(
            "/api/v1/break-categories/1",
            json={"round_ids": [1, 2]},
        )
        saved = client.get("/api/v1/break-categories/1").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-drawn"
    assert saved["round_ids"] == [1]


def test_category_cannot_take_a_round_that_another_has_drawn() -> None:
    """Its debates could never be drawn there."""
    with http_client() as client:
        _add_category(client)
        for team_id in (1, 2, 3, 4):
            client.post(
                "/api/v1/teams",
                json={"name": f"Manchester {team_id}", "tournament_id": 1},
            )
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _add_elimination_round(client, "Final", sequence=1)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        client.post(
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
        response = client.patch(
            "/api/v1/break-categories/2",
            json={"round_ids": [1]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-drawn"
