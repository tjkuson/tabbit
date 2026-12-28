import html
import http
import json

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_round(client: TestClient, rooms: str, *extra_teams: str) -> None:
    """Draw a round in these rooms, with four teams and any extra ones."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A", *extra_teams):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none", "none"],
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": rooms})
    client.post("/tournaments/iv/rounds/1/draw")


def _give_draw(client: TestClient, *, room_name: str) -> str:
    """Give debate 1 in a room, without judges, as the form on the draw page does."""
    debate = client.get("/api/v1/debates/1").json()
    announced = {
        "debate_id": 1,
        "room_name": room_name,
        "team_ids": debate["team_ids"],
        "judges": [],
    }
    return json.dumps({"debates": [announced]}, separators=(",", ":"))


def test_rooms_are_added_from_a_list() -> None:
    """Each line is the name of a room, and blank lines are left out."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post(
            "/tournaments/iv/rooms",
            data={"names": "Simon 3.41\r\n\r\n Simon 3.40 \r\n"},
        )
        rooms = client.get("/api/v1/rooms", params={"tournament_id": 1}).json()

    assert [room["name"] for room in rooms] == ["Simon 3.41", "Simon 3.40"]


def test_list_with_a_repeated_room_is_refused() -> None:
    """Two buildings can number their rooms alike, so a repeat could be a mistake."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/rooms", data={"names": "1.01"})
        response = client.post(
            "/tournaments/iv/rooms",
            data={"names": "1.01\n2.02\n2.02\n3.03"},
        )
        rooms = client.get("/api/v1/rooms", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "More than one room would be called 1.01, 2.02." in response.text
    assert [room["name"] for room in rooms] == ["1.01"]


def test_room_moves_to_a_position_in_the_list() -> None:
    """The other rooms stay in order around it."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post(
            "/tournaments/iv/rooms",
            data={"names": "Simon 3.40\nSimon 3.41\nSimon 3.42\nSimon 3.43"},
        )
        client.post("/tournaments/iv/rooms/1/position", data={"position": 3})
        rooms = client.get("/api/v1/rooms", params={"tournament_id": 1}).json()

    assert [room["id"] for room in rooms] == [2, 3, 1, 4]


def test_room_is_renamed() -> None:
    """A room's page shows its new name, and refuses one that is taken."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
        renamed = client.post("/tournaments/iv/rooms/1", data={"name": "Roscoe 1.01"})
        refused = client.post("/tournaments/iv/rooms/1", data={"name": "Simon 3.41"})

    assert "Roscoe 1.01" in renamed.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a room called "Simon 3.41"' in refused.text


def test_only_an_unused_room_can_be_deleted() -> None:
    """A room in a draw is kept, even if its page was opened before the draw."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        used = client.get("/tournaments/iv/rooms/1")
        refused = client.post("/tournaments/iv/rooms/1/delete")
        unused = client.get("/tournaments/iv/rooms/2")
        rooms = client.post("/tournaments/iv/rooms/2/delete")

    assert "Delete Simon 3.40" not in used.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Delete Simon 3.41" in unused.text
    assert "Simon 3.40" in rooms.text
    assert "Simon 3.41" not in rooms.text


def test_draw_page_is_in_order_of_room_and_team() -> None:
    """Debates are in the order of the list of rooms, and then teams are by name."""
    extra_teams = ("Manchester B", "Imperial B", "Oxford B", "Zagreb B")
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41", *extra_teams)
        client.post("/tournaments/iv/rooms/2/position", data={"position": 1})
        page = client.get("/tournaments/iv/rounds/1/draw").text

    by_room, by_team = page.split("By team")
    assert by_room.index("Simon 3.41") < by_room.index("Simon 3.40")
    assert (
        by_team.index("Imperial A")
        < by_team.index("Imperial B")
        < by_team.index("Manchester A")
        < by_team.index("Zagreb B")
    )


def test_round_says_how_many_rooms_it_needs() -> None:
    """A round without enough rooms cannot be drawn, and leads to adding more."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        refused = client.post("/tournaments/iv/rounds/1/draw")
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Add 1 room" in response.text
    assert "<button>Draw Round 1</button>" not in response.text


def test_undrawn_round_has_no_draw_page() -> None:
    """There is nothing to show or announce before a round is drawn."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        page = client.get("/tournaments/iv/rounds/1/draw")
        announced = client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": '{"debates":[]}'},
        )

    assert page.status_code == http.HTTPStatus.NOT_FOUND
    assert announced.status_code == http.HTTPStatus.NOT_FOUND


def test_round_lists_moves_to_announce() -> None:
    """A debate that moves after the announcement is listed until that is announced.

    Its teams are in the order of the debate, so nobody seems to have swapped.
    """
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        drawn = client.get("/tournaments/iv/rounds/1")
        client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": _give_draw(client, room_name="Simon 3.40")},
        ).raise_for_status()
        told = client.get("/tournaments/iv/rounds/1")
        moved = client.post(
            "/tournaments/iv/rounds/1/draw/rooms",
            data={"room_ids": '{"1": 2}'},
        )
        now = _give_draw(client, room_name="Simon 3.41")
        client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": now},
        ).raise_for_status()
        announced = client.get("/tournaments/iv/rounds/1")

    _, to_announce = moved.text.split("Changes to announce")
    positions = [
        "Opening government",
        "Opening opposition",
        "Closing government",
        "Closing opposition",
    ]
    assert sorted(positions, key=to_announce.index) == positions
    assert (
        to_announce.index("Simon 3.40")
        < to_announce.index("Manchester A")
        < to_announce.index("Simon 3.41")
    )
    assert now in html.unescape(to_announce)
    assert "It has not been announced" in drawn.text
    for page in (told, announced):
        assert "It has not been announced" not in page.text
        assert "Changes to announce" not in page.text


def test_draw_page_can_be_marked_as_announced_until_it_is() -> None:
    """The form sends back the draw shown, and is offered again after a change."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        shown = client.get("/tournaments/iv/rounds/1/draw")
        first = _give_draw(client, room_name="Simon 3.40")
        announced = client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": first},
        )
        client.post(
            "/tournaments/iv/rounds/1/draw/rooms",
            data={"room_ids": '{"1": 2}'},
        )
        moved = client.get("/tournaments/iv/rounds/1/draw")

    assert first in html.unescape(shown.text)
    assert "This draw has been announced" in announced.text
    assert "Mark this draw as announced" not in announced.text
    assert "This draw has been announced" not in moved.text
    assert "Mark this draw as announced" in moved.text


def test_old_draw_page_cannot_announce_a_newer_draw() -> None:
    """A draw is not marked as announced by a page that shows the one before it."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40")
        first = _give_draw(client, room_name="Simon 3.40")
        client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debates": '{"debate_id": 1, "revision": 0}'},
        )
        client.post("/tournaments/iv/rounds/1/draw")
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": first},
        )
        page = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "It has not been announced" in page.text


def test_move_page_offers_spare_rooms_and_swaps() -> None:
    """Each choice says where debates would go, and a swap names the other teams."""
    extra_teams = ("Manchester B", "Imperial B", "Oxford B", "Zagreb B")
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41\nSimon 3.42", *extra_teams)
        page = client.get("/tournaments/iv/debates/1/room").text

        [first, second] = client.get(
            "/api/v1/debates", params={"tournament_id": 1}
        ).json()
        team_id = second["team_ids"]["opening_government"]
        team = client.get(f"/api/v1/teams/{team_id}").json()

    spare, swaps = page.split("Swap rooms with another debate")
    swap = f'{{"1": {second["room_id"]}, "2": {first["room_id"]}}}'
    assert """value='{"1": 3}'""" in spare
    assert spare.count('name="room_ids"') == 1
    assert f"value='{swap}'" in swaps
    assert team["name"] in swaps


def test_debate_cannot_move_to_a_room_that_is_gone() -> None:
    """Choosing a room that was deleted after the page was opened is refused."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        client.post("/tournaments/iv/rooms/2/delete")
        response = client.post(
            "/tournaments/iv/rounds/1/draw/rooms",
            data={"room_ids": '{"1": 2}'},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed" in response.text
