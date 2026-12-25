import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_rounds(client: TestClient, *, teams: int, rooms: int) -> None:
    """Create a tournament with three rounds, and teams that have one speaker each."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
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


def _save_ballot(client: TestClient, debate_id: int) -> None:
    """Save a ballot that ranks the teams in the order of their positions."""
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
        f"/api/v1/debates/{debate_id}/ballot",
        json={"type": "preliminary", "revision": 0, "speeches": speeches},
    ).raise_for_status()


def test_round_starts_with_the_rooms_of_the_one_before() -> None:
    """A new round copies the round before it, whatever the later rounds use."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=2)
        client.put("/api/v1/rounds/2/rooms/1", json={"is_available": False})
        client.put("/api/v1/rounds/3/rooms/2", json={"is_available": False})
        client.patch("/api/v1/rounds/3", json={"sequence": 4})
        created = client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        rooms = client.get(f"/api/v1/rounds/{created.json()['id']}/rooms").json()

    assert rooms == [
        {"room_id": 1, "is_available": False},
        {"room_id": 2, "is_available": True},
    ]


def test_elimination_round_starts_with_the_rooms_of_the_round_before() -> None:
    """The semi-finals follow the last preliminary round, and the final follows them."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=2)
        client.put("/api/v1/rounds/3/rooms/1", json={"is_available": False})
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Semi-finals",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.put("/api/v1/rounds/4/rooms/2", json={"is_available": False})
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 2,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        rooms = client.get("/api/v1/rounds/5/rooms").json()

    assert rooms == [
        {"room_id": 1, "is_available": False},
        {"room_id": 2, "is_available": False},
    ]


def test_round_does_not_start_with_the_rooms_of_another_tournament() -> None:
    """The first round of a tournament can use every room, whatever others use."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=1)
        client.put("/api/v1/rounds/3/rooms/1", json={"is_available": False})
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        client.post("/api/v1/rooms", json={"name": "Room 1", "tournament_id": 2})
        response = client.post(
            "/api/v1/rounds",
            json={"name": "Round 4", "sequence": 4, "tournament_id": 2},
        )
        rooms = client.get("/api/v1/rounds/4/rooms").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert rooms == [{"room_id": 2, "is_available": True}]


def test_changing_a_round_leaves_other_rounds_alone() -> None:
    """Each round has its own rooms, so changing or deleting one affects no other."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=1)
        client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        client.put("/api/v1/rounds/2/rooms/1", json={"is_available": False})
        client.put("/api/v1/rounds/1/rooms/1", json={"is_available": True})
        first = client.get("/api/v1/rounds/1/rooms").json()
        client.delete("/api/v1/rounds/1")
        second = client.get("/api/v1/rounds/2/rooms").json()
        third = client.get("/api/v1/rounds/3/rooms").json()

    assert first == [{"room_id": 1, "is_available": True}]
    assert second == [{"room_id": 1, "is_available": False}]
    assert third == [{"room_id": 1, "is_available": True}]


def test_draw_uses_the_first_available_rooms() -> None:
    """A room that is not available is passed over, and spare ones are left empty."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=3)
        client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        [debate] = client.post("/api/v1/rounds/1/draw").json()

    assert debate["room_id"] == 2


def test_draw_needs_a_room_for_every_debate() -> None:
    """A round with too few available rooms is not drawn, and says how many it needs."""
    with http_client() as client:
        _create_rounds(client, teams=8, rooms=2)
        client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        response = client.post("/api/v1/rounds/1/draw")
        debates = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["missing_rooms"] == 1
    assert debates == []


def test_losing_a_room_moves_its_debate() -> None:
    """The debate goes to the first spare room in the list."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=3)
        client.post("/api/v1/rounds/1/draw")
        response = client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        [debate] = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debate["room_id"] == 2


def test_debate_with_a_ballot_keeps_its_room() -> None:
    """A round can lose a room without changing where a debate was held."""
    with http_client() as client:
        _create_rounds(client, teams=8, rooms=3)
        before = client.post("/api/v1/rounds/1/draw").json()
        _save_ballot(client, 1)
        response = client.put(
            f"/api/v1/rounds/1/rooms/{before[0]['room_id']}",
            json={"is_available": False},
        )
        after = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert after == before


def test_debate_can_move_to_a_room_from_an_earlier_round() -> None:
    """A room is only taken by the debates in the same round."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=2)
        client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        [earlier] = client.post("/api/v1/rounds/1/draw").json()
        _save_ballot(client, 1)
        client.post("/api/v1/rounds/2/draw")
        response = client.patch(
            "/api/v1/rounds/2/draw/rooms",
            json={"moves": [{"debate_id": 2, "room_id": 2}]},
        )

    assert earlier["room_id"] == 2
    assert response.status_code == http.HTTPStatus.NO_CONTENT


def test_draw_can_be_deleted_after_an_earlier_round() -> None:
    """Ballots from an earlier round do not keep the draw, and are not deleted."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=1)
        client.post("/api/v1/rounds/1/draw")
        _save_ballot(client, 1)
        client.post("/api/v1/rounds/2/draw")
        response = client.delete("/api/v1/rounds/2/draw")
        ballot = client.get("/api/v1/debates/1/ballot")

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert ballot.status_code == http.HTTPStatus.OK


def test_room_is_kept_if_its_debate_has_nowhere_to_go() -> None:
    """A change that would leave a debate without a room changes nothing."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=1)
        before = client.post("/api/v1/rounds/1/draw").json()
        response = client.put("/api/v1/rounds/1/rooms/1", json={"is_available": False})
        after = client.get("/api/v1/debates").json()
        rooms = client.get("/api/v1/rounds/1/rooms").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert after == before
    assert rooms == [{"room_id": 1, "is_available": True}]


@pytest.mark.parametrize("noun", ["rooms", "judges"])
def test_finished_round_keeps_its_rooms_and_judges(noun: str) -> None:
    """Who and where the debates were is a matter of record."""
    with http_client() as client:
        _create_rounds(client, teams=4, rooms=2)
        client.post(
            "/api/v1/judges",
            json={
                "name": "Marie Stopes",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        path = f"/api/v1/rounds/1/{noun}/1"
        client.post("/api/v1/rounds/1/draw")
        before = client.put(path, json={"is_available": True})
        _save_ballot(client, 1)
        after = client.put(path, json={"is_available": False})

    assert before.status_code == http.HTTPStatus.NO_CONTENT
    assert after.status_code == http.HTTPStatus.CONFLICT
    assert after.json()["type"] == "/problems/round-finished"


def test_round_only_has_rooms_from_its_own_tournament() -> None:
    """Another tournament's room is not found in the round."""
    with http_client() as client:
        _create_rounds(client, teams=0, rooms=1)
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        client.post("/api/v1/rooms", json={"name": "Room 1", "tournament_id": 2})
        changed = client.put("/api/v1/rounds/1/rooms/2", json={"is_available": False})
        rooms = client.get("/api/v1/rounds/1/rooms").json()

    assert changed.status_code == http.HTTPStatus.NOT_FOUND
    assert [room["room_id"] for room in rooms] == [1]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (http.HTTPMethod.GET, "/api/v1/rounds/1/rooms", None),
        (http.HTTPMethod.PUT, "/api/v1/rounds/1/rooms/1", {"is_available": True}),
    ],
)
def test_missing_round_has_no_rooms(
    method: http.HTTPMethod,
    path: str,
    body: dict[str, bool] | None,
) -> None:
    """The rooms of a round that does not exist cannot be listed or changed."""
    with http_client() as client:
        response = client.request(method, path, json=body)

    assert response.json()["detail"] == "Round not found."
    assert response.status_code == http.HTTPStatus.NOT_FOUND
