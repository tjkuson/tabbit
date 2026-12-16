import http

import pytest

from tabbit.testing import http_client


def test_created_room_can_be_fetched() -> None:
    """Creating a room says where to find it."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        created = client.post(
            "/api/v1/rooms",
            json={"name": "Simon 3.40", "tournament_id": 1},
        )
        response = client.get(created.headers["Location"])

    assert created.status_code == http.HTTPStatus.CREATED
    assert response.json() == {"id": 1, "name": "Simon 3.40", "tournament_id": 1}


def test_room_names_are_unique_in_a_tournament() -> None:
    """A room cannot be given the name of another one, when it is added or later."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 1})
        client.post("/api/v1/rooms", json={"name": "Simon 3.41", "tournament_id": 1})
        created = client.post(
            "/api/v1/rooms",
            json={"name": "Simon 3.40", "tournament_id": 1},
        )
        renamed = client.patch("/api/v1/rooms/2", json={"name": "Simon 3.40"})

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert renamed.status_code == http.HTTPStatus.CONFLICT


def test_patch_without_a_name_keeps_it() -> None:
    """A field that is left out of a patch does not change."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 1})
        response = client.patch("/api/v1/rooms/1", json={})

    assert response.json() == {"id": 1, "name": "Simon 3.40", "tournament_id": 1}


def test_rooms_are_filtered_by_tournament_and_name() -> None:
    """Both filters apply together."""
    with http_client() as client:
        for tournament_id, (name, slug) in enumerate(
            [("Manchester IV", "manchesteriv"), ("Zagreb Open", "zagrebopen")],
            start=1,
        ):
            client.post("/api/v1/tournaments", json={"name": name, "slug": slug})
            for room in ("Simon 3.40", "Roscoe 1.01"):
                client.post(
                    "/api/v1/rooms",
                    json={"name": room, "tournament_id": tournament_id},
                )
        response = client.get(
            "/api/v1/rooms",
            params={"tournament_id": 2, "name": "simon"},
        )

    assert response.json() == [{"id": 3, "name": "Simon 3.40", "tournament_id": 2}]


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
        ([2, 1], http.HTTPStatus.CONFLICT),
        ([3, 2, 1, 1], http.HTTPStatus.UNPROCESSABLE_CONTENT),
    ],
    ids=["missing", "repeated"],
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


@pytest.mark.parametrize(
    ("method", "body"),
    [
        (http.HTTPMethod.GET, None),
        (http.HTTPMethod.PATCH, {"name": "Simon 3.40"}),
        (http.HTTPMethod.DELETE, None),
    ],
)
def test_missing_room_is_not_found(
    method: http.HTTPMethod,
    body: dict[str, str] | None,
) -> None:
    """A room that does not exist cannot be fetched, changed, or deleted."""
    with http_client() as client:
        response = client.request(method, "/api/v1/rooms/1", json=body)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Room not found."}
