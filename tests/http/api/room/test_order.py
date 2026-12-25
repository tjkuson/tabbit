import http

import pytest

from tabbit.testing import http_client


def test_rooms_are_used_in_the_order_given() -> None:
    """Changing the order of the rooms changes which of them a draw uses."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        for room in ("Simon 3.40", "Simon 3.41", "Simon 3.42"):
            client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = client.put(
            "/api/v1/tournaments/1/room-order",
            json={"room_ids": [2, 3, 1]},
        )
        [debate] = client.post("/api/v1/rounds/1/draw").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debate["room_id"] == 2


@pytest.mark.parametrize(
    ("room_ids", "status_code"),
    [
        pytest.param([2, 1], http.HTTPStatus.CONFLICT, id="missing"),
        pytest.param(
            [3, 2, 1, 1],
            http.HTTPStatus.UNPROCESSABLE_CONTENT,
            id="repeated",
        ),
    ],
)
def test_order_has_every_room_once(
    room_ids: list[int],
    status_code: http.HTTPStatus,
) -> None:
    """An order that leaves out or repeats a room is refused, and changes nothing."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for room in ("Simon 3.40", "Simon 3.41", "Simon 3.42"):
            client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
        response = client.put(
            "/api/v1/tournaments/1/room-order",
            json={"room_ids": room_ids},
        )
        order = client.get("/api/v1/tournaments/1/room-order").json()

    assert response.status_code == status_code
    assert order == {"room_ids": [1, 2, 3]}


def test_order_leaves_out_other_tournaments() -> None:
    """Each tournament has its own order, so it does not name the others' rooms."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 1})
        client.post("/api/v1/rooms", json={"name": "Simon 3.41", "tournament_id": 1})
        client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 2})
        response = client.put(
            "/api/v1/tournaments/1/room-order",
            json={"room_ids": [2, 1]},
        )
        order = client.get("/api/v1/tournaments/1/room-order").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert order == {"room_ids": [2, 1]}


@pytest.mark.parametrize(
    ("method", "body"),
    [(http.HTTPMethod.GET, None), (http.HTTPMethod.PUT, {"room_ids": []})],
)
def test_missing_tournament_has_no_room_order(
    method: http.HTTPMethod,
    body: dict[str, list[int]] | None,
) -> None:
    """The order of a tournament that does not exist is not found."""
    with http_client() as client:
        response = client.request(method, "/api/v1/tournaments/1/room-order", json=body)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
