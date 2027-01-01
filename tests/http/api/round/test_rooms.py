import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_rounds(client: TestClient, *, teams: int, rooms: int) -> None:
    """Create a tournament with three rounds, and teams that have one speaker each."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Emmeline", "team_id": team_id, "institution_id": None},
        )
    for room_id in range(1, rooms + 1):
        client.post(
            "/api/v1/rooms",
            json={"name": f"Room {room_id}", "tournament_id": 1},
        )
    for sequence in (1, 2, 3):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )


def _save_result(client: TestClient, debate_id: int) -> None:
    """Save a result that ranks the teams in the order of their positions."""
    team_ids = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    speeches = {
        position: [{"speaker_id": team_id, "points": points[position]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        f"/api/v1/debates/{debate_id}/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def test_round_starts_with_the_rooms_of_the_one_before() -> None:
    """A new round copies the round before it, whatever the later rounds use."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=2)
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/3/availability",
            json={"rooms": [{"room_id": 2, "is_available": False}]},
        )
        client.patch("/api/v1/rounds/3", json={"sequence": 4})
        created = client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        rooms = client.get(
            f"/api/v1/rounds/{created.json()['id']}/availability"
        ).json()["rooms"]

    assert rooms == [
        {"room_id": 1, "is_available": False},
        {"room_id": 2, "is_available": True},
    ]


def test_elimination_round_starts_with_the_rooms_of_the_round_before() -> None:
    """The semi-finals follow the last preliminary round, and the final follows them."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=2)
        client.patch(
            "/api/v1/rounds/3/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Semi-finals",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.patch(
            "/api/v1/rounds/4/availability",
            json={"rooms": [{"room_id": 2, "is_available": False}]},
        )
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 2,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        rooms = client.get("/api/v1/rounds/5/availability").json()["rooms"]

    assert rooms == [
        {"room_id": 1, "is_available": False},
        {"room_id": 2, "is_available": False},
    ]


def test_round_does_not_start_with_the_rooms_of_another_tournament() -> None:
    """The first round of a tournament can use every room, whatever others use."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=1)
        client.patch(
            "/api/v1/rounds/3/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/rooms", json={"name": "Room 1", "tournament_id": 2})
        response = client.post(
            "/api/v1/rounds",
            json={"name": "Round 4", "sequence": 4, "tournament_id": 2},
        )
        rooms = client.get("/api/v1/rounds/4/availability").json()["rooms"]

    assert response.status_code == http.HTTPStatus.CREATED
    assert rooms == [{"room_id": 2, "is_available": True}]


def test_changing_a_round_leaves_other_rounds_alone() -> None:
    """Each round has its own rooms, so changing or deleting one affects no other."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=1)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": True}]},
        )
        first = client.get("/api/v1/rounds/1/availability").json()["rooms"]
        client.delete("/api/v1/rounds/1")
        second = client.get("/api/v1/rounds/2/availability").json()["rooms"]
        third = client.get("/api/v1/rounds/3/availability").json()["rooms"]

    assert first == [{"room_id": 1, "is_available": True}]
    assert second == [{"room_id": 1, "is_available": False}]
    assert third == [{"room_id": 1, "is_available": True}]


def test_draw_uses_the_first_available_rooms() -> None:
    """A room that is not available is passed over, and spare ones are left empty."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=3)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        [debate] = client.post("/api/v1/rounds/1/draw").json()

    assert debate["room_id"] == 2


def test_draw_needs_a_room_for_every_debate() -> None:
    """A round with too few available rooms is not drawn, and says how many it needs."""
    with http_client() as client:
        _create_rounds(client, teams=8, rooms=2)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        response = client.post("/api/v1/rounds/1/draw")
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["missing_rooms"] == 1
    assert debates == []


def test_losing_a_room_moves_its_debate() -> None:
    """The debate goes to the first spare room in the list."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=3)
        client.post("/api/v1/rounds/1/draw")
        response = client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        [debate] = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.OK
    assert debate["room_id"] == 2


def test_debate_with_a_result_keeps_its_room() -> None:
    """A round can lose a room without changing where a debate was held."""
    with http_client() as client:
        _create_rounds(client, teams=8, rooms=3)
        client.post("/api/v1/rounds/1/draw")
        _save_result(client, 1)
        before = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        response = client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": before[0]["room_id"], "is_available": False}]},
        )
        after = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.OK
    assert after == before


def test_debate_can_move_to_a_room_from_an_earlier_round() -> None:
    """A room is only taken by the debates in the same round."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=2)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        )
        [earlier] = client.post("/api/v1/rounds/1/draw").json()
        _save_result(client, 1)
        client.post("/api/v1/rounds/2/draw")
        response = client.patch(
            "/api/v1/rounds/2/draw/rooms",
            json={"moves": [{"debate_id": 2, "room_id": 2}]},
        )

    assert earlier["room_id"] == 2
    assert response.status_code == http.HTTPStatus.OK


def test_draw_can_be_deleted_after_an_earlier_round() -> None:
    """Results from an earlier round do not keep the draw, and are not deleted."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=1)
        client.post("/api/v1/rounds/1/draw")
        _save_result(client, 1)
        client.post("/api/v1/rounds/2/draw")
        response = client.delete("/api/v1/rounds/2/draw")
        result = client.get("/api/v1/debates/1/result")

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert result.status_code == http.HTTPStatus.OK


def test_nothing_changes_if_a_debate_would_have_no_room() -> None:
    """The judge who was to become unavailable in the same request is still available."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=1)
        client.post(
            "/api/v1/judges",
            json={
                "name": "Mary Somerville",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        debates = client.post("/api/v1/rounds/1/draw").json()
        before = client.get("/api/v1/rounds/1/availability").json()
        response = client.patch(
            "/api/v1/rounds/1/availability",
            json={
                "judges": [{"judge_id": 1, "is_available": False}],
                "rooms": [{"room_id": 1, "is_available": False}],
            },
        )
        after = client.get("/api/v1/rounds/1/availability").json()
        debates_after = client.get(
            "/api/v1/debates",
            params={"tournament_id": 1},
        ).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-shortage"
    assert after == before
    assert debates_after == debates


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"rooms": [{"room_id": 1, "is_available": False}]}, id="room"),
        pytest.param({"judges": [{"judge_id": 1, "is_available": False}]}, id="judge"),
    ],
)
def test_finished_round_keeps_its_rooms_and_judges(
    change: dict[str, list[dict[str, int]]],
) -> None:
    """Who and where the debates were is a matter of record."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=2)
        client.post(
            "/api/v1/judges",
            json={
                "name": "Mary Somerville",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post("/api/v1/rounds/1/draw")
        _save_result(client, 1)
        response = client.patch("/api/v1/rounds/1/availability", json=change)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-finished"
