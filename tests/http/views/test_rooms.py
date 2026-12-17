import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_round(client: TestClient, rooms: str, *extra_teams: str) -> None:
    """Draw a round in these rooms, with four teams and any extra ones.

    Team 1 has speakers 1 and 2, and so on.
    """
    client.post("/", data={"name": "Manchester IV", "slug": "iv"})
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A", *extra_teams):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "first_speaker": "Alan Turing",
                "first_institution_id": "none",
                "second_speaker": "Emmeline Pankhurst",
                "second_institution_id": "none",
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": rooms})
    client.post("/tournaments/iv/rounds", data={"sequence": 1})
    client.post("/tournaments/iv/rounds/1/draw")


def _save_ballot(client: TestClient) -> None:
    """Save a ballot for debate 1 that ranks the teams by their position."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    speeches = {
        position: [{"speaker_id": team_id * 2, "points": points[position]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/ballot",
        json={"revision": 0, "speeches": speeches},
    ).raise_for_status()


def test_rooms_are_added_from_a_list() -> None:
    """Each line is the name of a room, and blank lines are left out."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post(
            "/tournaments/iv/rooms",
            data={"names": "Simon 3.41\r\n\r\n Simon 3.40 \r\n"},
        )
        rooms = client.get("/api/v1/rooms").json()

    assert [room["name"] for room in rooms] == ["Simon 3.41", "Simon 3.40"]


def test_list_with_a_repeated_room_is_refused() -> None:
    """Two buildings can number their rooms alike, so a repeat could be a mistake."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rooms", data={"names": "1.01"})
        response = client.post(
            "/tournaments/iv/rooms",
            data={"names": "1.01\n2.02\n2.02\n3.03"},
        )
        rooms = client.get("/api/v1/rooms").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "More than one room would be called 1.01, 2.02." in response.text
    assert [room["name"] for room in rooms] == ["1.01"]


def test_room_moves_to_a_position_in_the_list() -> None:
    """The other rooms stay in order around it."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post(
            "/tournaments/iv/rooms",
            data={"names": "Simon 3.40\nSimon 3.41\nSimon 3.42\nSimon 3.43"},
        )
        client.post("/tournaments/iv/rooms/1/position", data={"position": 3})
        order = client.get("/api/v1/tournaments/1/room-order").json()

    assert order == {"room_ids": [2, 3, 1, 4]}


def test_room_is_renamed() -> None:
    """A room's page shows its new name, and refuses one that is taken."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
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
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        refused = client.post("/tournaments/iv/rounds/1/draw")
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Add 1 room" in response.text
    assert "<button>Draw Round 1</button>" not in response.text


def test_undrawn_round_has_no_draw_page() -> None:
    """There is nothing to show or announce before a round is drawn."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        page = client.get("/tournaments/iv/rounds/1/draw")
        announced = client.post(
            "/tournaments/iv/rounds/1/draw/announced-rooms",
            data={"room_names": '{"1": "Simon 3.40"}'},
        )

    assert page.status_code == http.HTTPStatus.NOT_FOUND
    assert announced.status_code == http.HTTPStatus.CONFLICT


def test_round_lists_moves_to_announce() -> None:
    """A debate that moves after the draw is listed until its new room is announced."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        drawn = client.get("/tournaments/iv/rounds/1")
        moved = client.post(
            "/tournaments/iv/rounds/1/draw/rooms",
            data={"room_ids": '{"1": 2}'},
        )
        announced = client.post(
            "/tournaments/iv/rounds/1/draw/announced-rooms",
            data={"room_names": '{"1": "Simon 3.41"}'},
        )

    _, to_announce = moved.text.split("Debates that have moved")
    assert (
        to_announce.index("Simon 3.40")
        < to_announce.index("Simon 3.41")
        < to_announce.index("Manchester A")
    )
    assert """value='{"1": "Simon 3.41"}'""" in to_announce
    assert "Debates that have moved" not in drawn.text
    assert "Debates that have moved" not in announced.text


def test_move_page_offers_spare_rooms_and_swaps() -> None:
    """Each choice says where debates would go, and a swap names the other teams."""
    extra_teams = ("Manchester B", "Imperial B", "Oxford B", "Zagreb B")
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41\nSimon 3.42", *extra_teams)
        page = client.get("/tournaments/iv/debates/1/room").text

        [first, second] = client.get("/api/v1/debates").json()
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


@pytest.mark.parametrize("noun", ["rooms", "judges"])
def test_finished_round_keeps_its_rooms_and_judges(noun: str) -> None:
    """Those of a finished round are not offered for change, and are refused."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40\nSimon 3.41")
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Marie Stopes",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        before = client.get("/tournaments/iv/rounds/1")
        _save_ballot(client)
        after = client.get("/tournaments/iv/rounds/1")
        refused = client.post(
            f"/tournaments/iv/rounds/1/{noun}",
            data={"available_before": [1], "rounds": "this_and_later"},
        )

    assert f"Change the {noun} for Round 1" in before.text
    assert f"Change the {noun} for Round 1" not in after.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_renamed_room_has_to_be_announced() -> None:
    """A new name counts as a new room, until the debate has been held."""
    with http_client() as client:
        _draw_round(client, "To be confirmed")
        client.post("/tournaments/iv/rooms/1", data={"name": "Simon 3.40"})
        renamed = client.get("/tournaments/iv/rounds/1")
        _save_ballot(client)
        held = client.get("/tournaments/iv/rounds/1")

    assert "To be confirmed" in renamed.text
    assert "Debates that have moved" in renamed.text
    assert "Debates that have moved" not in held.text


def test_ticks_can_be_filled_in_together() -> None:
    """Every room can be ticked or unticked at once, which saves nothing yet."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post(
            "/tournaments/iv/rounds/1/rooms",
            data={"available_before": [1, 2], "available": [2], "rounds": "this"},
        )
        page = "/tournaments/iv/rounds/1/rooms"
        ticked = client.get(page, params={"tick": "all"})
        unticked = client.get(page, params={"tick": "none"})
        saved = client.get(page)

    assert ticked.text.count("checked") == 2
    assert unticked.text.count("checked") == 0
    assert saved.text.count("checked") == 1
    assert saved.text.count("available_before") == 1


def test_change_can_include_later_rounds() -> None:
    """A room that is lost for good is lost in the rounds that already exist."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40"})
        for sequence in (1, 2, 3):
            client.post("/tournaments/iv/rounds", data={"sequence": sequence})
        client.post(
            "/tournaments/iv/rounds/2/rooms",
            data={"available_before": [1], "rounds": "this_and_later"},
        )
        rounds = [
            client.get(f"/api/v1/rounds/{round_id}/rooms").json()
            for round_id in (1, 2, 3)
        ]

    assert [room["is_available"] for [room] in rounds] == [True, False, False]


def test_old_page_keeps_changes_to_other_rooms() -> None:
    """Saving changes only the rooms whose ticks were changed on that page."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post(
            "/tournaments/iv/rounds/1/rooms",
            data={"available_before": [1, 2], "available": [2], "rounds": "this"},
        )
        client.post(
            "/tournaments/iv/rounds/1/rooms",
            data={"available_before": [1, 2], "available": [1], "rounds": "this"},
        )
        rooms = client.get("/api/v1/rounds/1/rooms").json()

    assert [room["is_available"] for room in rooms] == [False, False]


def test_refused_ticks_stay_in_the_form() -> None:
    """Taking away a debate's only room is refused, and says what to do."""
    with http_client() as client:
        _draw_round(client, "Simon 3.40")
        response = client.post(
            "/tournaments/iv/rounds/1/rooms",
            data={"available_before": [1], "rounds": "this"},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Add 1 room" in response.text
    assert "checked" not in response.text
