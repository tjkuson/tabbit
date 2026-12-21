import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_two_debates(client: TestClient) -> None:
    """Draw a round with two debates and three rooms, where room 3 is spare.

    Each team has one speaker, whose ID is the same as the team's.
    """
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id in range(1, 9):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Emmeline", "team_id": team_id, "institution_id": None},
        )
    for room in ("Room 1", "Room 2", "Room 3"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _save_first_ballot(client: TestClient) -> None:
    """Save a ballot for debate 1 that ranks the teams by their position."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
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
        "/api/v1/debates/1/ballot",
        json={"revision": 0, "speeches": speeches},
    ).raise_for_status()


def test_debate_moves_to_a_spare_room() -> None:
    """Moving a debate to a spare room leaves the others alone."""
    with http_client() as client:
        _draw_two_debates(client)
        [_, other] = client.get("/api/v1/debates").json()
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        )
        [moved, other_after] = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert moved["room_id"] == 3
    assert other_after == other


def test_two_debates_swap_rooms() -> None:
    """Debates move at the same time, so each can take the room the other leaves."""
    with http_client() as client:
        _draw_two_debates(client)
        [first, second] = client.get("/api/v1/debates").json()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={
                "moves": [
                    {"debate_id": 1, "room_id": second["room_id"]},
                    {"debate_id": 2, "room_id": first["room_id"]},
                ],
            },
        )
        [first_after, second_after] = client.get("/api/v1/debates").json()

    assert first_after["room_id"] == second["room_id"]
    assert second_after["room_id"] == first["room_id"]


def test_debate_cannot_move_to_a_room_with_a_debate_in_it() -> None:
    """A debate is not moved out of its room unless the request says so."""
    with http_client() as client:
        _draw_two_debates(client)
        before = client.get("/api/v1/debates").json()
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": before[1]["room_id"]}]},
        )
        after = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-taken"
    assert after == before


def test_debate_cannot_move_to_an_unavailable_room() -> None:
    """A room that the round cannot use is refused, even if it is empty."""
    with http_client() as client:
        _draw_two_debates(client)
        client.put(
            "/api/v1/rounds/1/rooms/3",
            json={"is_available": False},
        )
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-unavailable"


def test_debate_cannot_move_to_another_tournament() -> None:
    """A room in a different tournament is refused."""
    with http_client() as client:
        _draw_two_debates(client)
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        client.post("/api/v1/rooms", json={"name": "Room 1", "tournament_id": 2})
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 4}]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-unavailable"


def test_room_with_a_debate_cannot_be_deleted() -> None:
    """Deleting the room would leave its debate without one. A spare room can go."""
    with http_client() as client:
        _draw_two_debates(client)
        used = client.delete("/api/v1/rooms/1")
        spare = client.delete("/api/v1/rooms/3")

    assert used.json()["type"] == "/problems/room-in-draw"
    assert spare.status_code == http.HTTPStatus.NO_CONTENT


def test_debate_with_a_ballot_does_not_move() -> None:
    """A debate that has been held stays where it was."""
    with http_client() as client:
        _draw_two_debates(client)
        _save_first_ballot(client)
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-held"


def test_debate_from_another_draw_does_not_move() -> None:
    """A debate that is not in the round's draw is refused."""
    with http_client() as client:
        _draw_two_debates(client)
        response = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 3, "room_id": 3}]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debates-not-in-draw"


def test_announced_room_is_the_last_one_announced() -> None:
    """A debate can move again before the announcement of its last move is recorded."""
    with http_client() as client:
        _draw_two_debates(client)
        drawn = client.get("/api/v1/debates/1").json()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        )
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": drawn["room_id"]}]},
        )
        response = client.put(
            "/api/v1/rounds/1/draw/announced-rooms",
            json={
                "rooms": [
                    {"debate_id": 1, "room_name": "Room 3"},
                    {"debate_id": 2, "room_name": "Room 2"},
                ],
            },
        )
        debate = client.get("/api/v1/debates/1").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debate["room_id"] == drawn["room_id"]
    assert debate["announced_room_name"] == "Room 3"


def test_announced_rooms_cover_the_whole_draw() -> None:
    """The rooms of other debates, such as an earlier draw's, are refused."""
    with http_client() as client:
        _draw_two_debates(client)
        before = client.get("/api/v1/debates/1").json()
        response = client.put(
            "/api/v1/rounds/1/draw/announced-rooms",
            json={"rooms": [{"debate_id": 1, "room_name": "Room 3"}]},
        )
        after = client.get("/api/v1/debates/1").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert after == before


@pytest.mark.parametrize(
    ("method", "path", "body", "loc"),
    [
        (
            http.HTTPMethod.PATCH,
            "/api/v1/rounds/1/draw/rooms",
            {
                "moves": [
                    {"debate_id": 1, "room_id": 2},
                    {"debate_id": 1, "room_id": 3},
                ],
            },
            ["body", "moves"],
        ),
        (
            http.HTTPMethod.PUT,
            "/api/v1/rounds/1/draw/announced-rooms",
            {
                "rooms": [
                    {"debate_id": 1, "room_name": "Room 3.204"},
                    {"debate_id": 1, "room_name": "Room 4.209"},
                ],
            },
            ["body", "rooms"],
        ),
    ],
    ids=["moved to two rooms", "announced in two rooms"],
)
def test_debate_cannot_be_given_two_rooms(
    method: http.HTTPMethod,
    path: str,
    body: dict[str, object],
    loc: list[str],
) -> None:
    """A request that names a debate twice is invalid, and the error says where."""
    with http_client() as client:
        response = client.request(method, path, json=body)

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == loc


def test_round_without_a_draw_has_no_debate_rooms() -> None:
    """There are no debates to move or announce until the round is drawn."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        moved = client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 1}]},
        )
        announced = client.put(
            "/api/v1/rounds/1/draw/announced-rooms",
            json={"rooms": [{"debate_id": 1, "room_name": "Room 3.204"}]},
        )

    assert moved.status_code == http.HTTPStatus.NOT_FOUND
    assert announced.status_code == http.HTTPStatus.NOT_FOUND
