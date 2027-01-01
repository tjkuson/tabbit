import http
import json

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_tournament(client: TestClient) -> None:
    """Add a tournament with three rounds, four teams, two judges, and two rooms."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 3,
            "format": "british_parliamentary",
        },
    )
    client.post("/tournaments/iv/institutions", data={"names": "Manchester\nZagreb"})
    for team, speaker in (
        ("Manchester A", "Alan Turing"),
        ("Imperial A", "Ada Lovelace"),
        ("Oxford A", "Dorothy Hodgkin"),
        ("Zagreb A", "Milka Trnina"),
    ):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": [speaker, "Emmeline Pankhurst"],
                "institution_ids": ["none", "none"],
            },
        )
    for judge, institution_id in (("Mary Somerville", "1"), ("Ivana Horvat", "2")):
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": judge,
                "institution_id": institution_id,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": "Room 3.204\nRoom 4.209"})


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


def _save_first_result(client: TestClient) -> None:
    """Draw Round 1 and save a result for its first debate, or its only one."""
    client.post("/tournaments/iv/rounds/1/draw")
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
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


@pytest.mark.parametrize(
    ("grid", "unticked"),
    [
        ("teams", {"team_id": 1, "is_available": False, "has_withdrawn": False}),
        ("judges", {"judge_id": 1, "availability": "unavailable"}),
        ("rooms", {"room_id": 1, "is_available": False}),
    ],
)
def test_box_is_for_one_round(grid: str, unticked: dict[str, object]) -> None:
    """Unticking it changes nothing else, and it can be ticked again."""
    with http_client() as client:
        _add_tournament(client)
        box = f"/tournaments/iv/availability/{grid}/1/rounds/2"
        client.post(box, data={"shown_round_ids": "[1, 2, 3]"})
        other_round = client.get("/api/v1/rounds/1/availability").json()
        after_untick = client.get("/api/v1/rounds/2/availability").json()
        client.post(
            box,
            data={"is_available": "true", "shown_round_ids": "[1, 2, 3]"},
        )
        after_tick = client.get("/api/v1/rounds/2/availability").json()

    changed = [row for row in after_untick[grid] if row not in other_round[grid]]
    assert changed == [unticked]
    assert after_tick == other_round


def test_grid_shows_who_misses_which_round() -> None:
    """Every box is ticked, apart from the one for the round that a judge misses."""
    with http_client() as client:
        _add_tournament(client)
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        page = client.get("/tournaments/iv/availability/judges").text

    _, after_label = page.split(
        'aria-label="Mary Somerville (Manchester, chair), Round 2"'
    )
    box, _ = after_label.split(">", maxsplit=1)
    assert "checked" not in box
    assert page.count(" checked") == 5


def test_many_boxes_change_together() -> None:
    """One change covers a run of rounds, elimination rounds included."""
    with http_client() as client:
        _add_tournament(client)
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post(
            "/tournaments/iv/availability/rooms",
            data={
                "is_available": "false",
                "row_ids": "[1, 2]",
                "first_position": 2,
                "last_position": 4,
                "shown_round_ids": "[1, 2, 3, 4]",
            },
        ).raise_for_status()
        rounds = [
            client.get(f"/api/v1/rounds/{round_id}/availability").json()["rooms"]
            for round_id in (1, 2, 3, 4)
        ]

    assert [[room["is_available"] for room in rooms] for rooms in rounds] == [
        [True, True],
        [False, False],
        [False, False],
        [False, False],
    ]


def test_first_round_comes_before_the_last() -> None:
    """Otherwise it would look as if something had been saved."""
    with http_client() as client:
        _add_tournament(client)
        refused = client.post(
            "/tournaments/iv/availability/rooms",
            data={
                "is_available": "false",
                "row_ids": "[1, 2]",
                "first_position": 3,
                "last_position": 2,
                "shown_round_ids": "[1, 2, 3]",
            },
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "The last round has to be the first one, or come after it" in refused.text
    assert refused.text.count(" checked") == 6


@pytest.mark.parametrize(
    ("grid", "search", "listed", "left_out"),
    [
        ("teams", "turing", "Manchester A", "Oxford A"),
        ("judges", "zagreb", "Ivana Horvat", "Mary Somerville"),
        ("rooms", "room 3", "Room 3.204", "Room 4.209"),
    ],
)
def test_search_finds_rows(
    grid: str,
    search: str,
    listed: str,
    left_out: str,
) -> None:
    """Teams are found by speaker too, and judges by institution."""
    with http_client() as client:
        _add_tournament(client)
        page = client.get(
            f"/tournaments/iv/availability/{grid}",
            params={"search": search},
        )

    assert listed in page.text
    assert left_out not in page.text


def test_judges_with_the_same_name_can_be_told_apart() -> None:
    """The wrong one could otherwise be sent home."""
    with http_client() as client:
        _add_tournament(client)
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "none",
                "highest_role": "trainee",
                "base_score": 2,
            },
        )
        page = client.get("/tournaments/iv/availability/judges")

    assert "Mary Somerville (Manchester, chair)" in page.text
    assert "Mary Somerville (trainee)" in page.text


@pytest.mark.parametrize("grid", ["teams", "judges", "rooms"])
def test_row_links_to_its_page(grid: str) -> None:
    """Two judges can have the same name, institution, and role."""
    with http_client() as client:
        _add_tournament(client)
        page = client.get(f"/tournaments/iv/availability/{grid}")
        linked = client.get(f"/tournaments/iv/{grid}/2")

    assert f'href="/tournaments/iv/{grid}/2"' in page.text
    assert linked.status_code == http.HTTPStatus.OK


def test_drawn_round_keeps_its_teams() -> None:
    """It is not on the page, and a page opened before the draw is refused."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        page = client.get("/tournaments/iv/availability/teams")
        refused = client.post(
            "/tournaments/iv/availability/teams/4/rounds/1",
            data={"shown_round_ids": "[1, 2, 3]"},
        )
        teams = client.get("/api/v1/rounds/1/availability").json()["teams"]

    assert page.text.count('type="checkbox"') == 8
    assert "Round 1" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert (
        "Nothing was changed for Zagreb A (Milka Trnina, Emmeline Pankhurst), Round 1."
        in refused.text
    )
    assert all(team["is_available"] for team in teams)


@pytest.mark.parametrize(
    ("grid", "kept"),
    [
        ("judges", {"judge_id": 1, "availability": "available"}),
        ("rooms", {"room_id": 1, "is_available": True}),
    ],
)
def test_finished_round_keeps_its_judges_and_rooms(
    grid: str,
    kept: dict[str, object],
) -> None:
    """They can change until then, as a judge may leave after the draw."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        drawn = client.get(f"/tournaments/iv/availability/{grid}")
        _save_first_result(client)
        finished = client.get(f"/tournaments/iv/availability/{grid}")
        refused = client.post(
            f"/tournaments/iv/availability/{grid}/1/rounds/1",
            data={"shown_round_ids": "[1, 2, 3]"},
        )
        availability = client.get("/api/v1/rounds/1/availability").json()

    assert drawn.text.count('type="checkbox"') == 6
    assert finished.text.count('type="checkbox"') == 4
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert kept in availability[grid]


def test_debates_keep_enough_rooms() -> None:
    """If one round would be short of rooms, no other round changes either."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        refused = client.post(
            "/tournaments/iv/availability/rooms",
            data={
                "is_available": "false",
                "row_ids": "[1, 2]",
                "first_position": 1,
                "last_position": 2,
                "shown_round_ids": "[1, 2, 3]",
            },
        )
        page = client.get("/tournaments/iv/availability/rooms")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Every debate needs a room, so 1 more must be available" in refused.text
    assert page.text.count(" checked") == 6


def test_moved_debate_is_pointed_out() -> None:
    """Its teams would go to the wrong room, even if the box is ticked again."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": _give_draw(client, room_name="Room 3.204")},
        ).raise_for_status()
        box = "/tournaments/iv/availability/rooms/1/rounds/1"
        unticked = client.post(box, data={"shown_round_ids": "[1, 2, 3]"})
        ticked = client.post(
            box,
            data={"is_available": "true", "shown_round_ids": "[1, 2, 3]"},
        )
        client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": _give_draw(client, room_name="Room 4.209")},
        ).raise_for_status()
        announced = client.get("/tournaments/iv/availability/rooms")

    for response in (unticked, ticked):
        assert "1 debate in Round 1 has moved to another room" in response.text
    assert "moved to another room" not in announced.text


def test_judge_on_a_debate_who_can_no_longer_come_is_pointed_out() -> None:
    """Their box can be unticked, but they stay on the debate until taken off it."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 1, "role": "chair"},
        )
        box = "/tournaments/iv/availability/judges/1/rounds/1"
        unticked = client.post(box, data={"shown_round_ids": "[1, 2, 3]"})
        ticked = client.post(
            box,
            data={"is_available": "true", "shown_round_ids": "[1, 2, 3]"},
        )

    assert "1 judge on a debate in Round 1 is not available" in unticked.text
    assert "on a debate in Round 1" not in ticked.text


@pytest.mark.parametrize(
    ("deleted", "box"),
    [("judges/1", "Round 2"), ("rounds/2", "Mary Somerville (Manchester, chair)")],
)
def test_tick_for_something_deleted_is_refused(deleted: str, box: str) -> None:
    """The judge or the round was deleted after the page was opened."""
    with http_client() as client:
        _add_tournament(client)
        client.post(f"/tournaments/iv/{deleted}/delete").raise_for_status()
        one = client.post(
            "/tournaments/iv/availability/judges/1/rounds/2",
            data={"shown_round_ids": "[1, 2, 3]"},
        )
        many = client.post(
            "/tournaments/iv/availability/judges",
            data={
                "is_available": "false",
                "row_ids": "[1]",
                "first_position": 1,
                "last_position": 3,
                "shown_round_ids": "[1, 2, 3]",
            },
        )

    assert one.status_code == http.HTTPStatus.CONFLICT
    assert f"Nothing was changed for {box}." in one.text
    assert many.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed." in many.text


def test_refusal_is_shown_without_any_rounds() -> None:
    """The last round was deleted after the page was opened."""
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
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        client.post("/tournaments/iv/rounds/1/delete").raise_for_status()
        refused = client.post(
            "/tournaments/iv/availability/rooms",
            data={
                "is_available": "false",
                "row_ids": "[1]",
                "first_position": 1,
                "last_position": 1,
                "shown_round_ids": "[1]",
            },
        )

    assert "Nothing was changed" in refused.text


def test_tick_is_saved_from_a_page_without_every_round() -> None:
    """The director is told to reload the page, as a round has been added since."""
    with http_client() as client:
        _add_tournament(client)
        response = client.post(
            "/tournaments/iv/availability/judges/1/rounds/2",
            data={"shown_round_ids": "[1, 2]"},
        )
        judges = client.get("/api/v1/rounds/2/availability").json()["judges"]

    assert response.status_code == http.HTTPStatus.OK
    assert "The rounds have changed since you opened this page" in response.text
    assert [judge["availability"] for judge in judges].count("unavailable") == 1


def test_totals_show_what_a_round_is_short_of() -> None:
    """The gaps in a later round can be seen while there is time to fill them."""
    with http_client() as client:
        _add_tournament(client)
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Emmeline Pankhurst",
                "institution_id": "none",
                "highest_role": "panellist",
                "base_score": 5,
            },
        )
        client.post(
            "/tournaments/iv/availability/judges",
            data={
                "is_available": "false",
                "row_ids": "[1, 2]",
                "first_position": 2,
                "last_position": 2,
                "shown_round_ids": "[1, 2, 3]",
            },
        )
        short_of_chairs = client.get("/tournaments/iv/availability/judges")
        short_of_teams = client.post(
            "/tournaments/iv/availability/teams/1/rounds/3",
            data={"shown_round_ids": "[1, 2, 3]"},
        )

    assert short_of_chairs.text.count("short)") == 1
    assert "1 (1 chair short)" in short_of_chairs.text
    assert "3 (add 1)" in short_of_teams.text


def test_debates_with_results_need_nothing_more() -> None:
    """Their rooms can go, and only the other debates are waiting for a chair."""
    with http_client() as client:
        _add_tournament(client)
        for team in ("Manchester B", "Imperial B", "Oxford B", "Zagreb B"):
            client.post(
                "/tournaments/iv/teams",
                data={
                    "name": team,
                    "speaker_names": ["Rosalind Franklin", "Niels Bohr"],
                    "institution_ids": ["none", "none"],
                },
            ).raise_for_status()
        _save_first_result(client)
        room_id = client.get("/api/v1/debates/1").json()["room_id"]
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": room_id, "is_available": False}]},
        ).raise_for_status()
        page = client.get("/tournaments/iv/availability/rooms")

    assert "1 debate without a chair" in page.text
    assert "short)" not in page.text


def test_late_team_has_missed_the_drawn_rounds() -> None:
    """It is only counted in the rounds that it can still debate in."""
    with http_client() as client:
        _add_tournament(client)
        client.post("/tournaments/iv/rounds/1/draw")
        client.post("/api/v1/teams", json={"name": "Zagreb B", "tournament_id": 1})
        page = client.get("/tournaments/iv/availability/judges")

    assert page.text.count("<td>4</td>") == 1
    assert page.text.count("5 (add 3)") == 2


def test_round_counts_what_it_can_use() -> None:
    """Other rounds, and other tournaments, make no difference."""
    with http_client() as client:
        _add_tournament(client)
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/zagrebopen/rooms", data={"names": "Room 1\nRoom 2"})
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        ).raise_for_status()
        first = client.get("/tournaments/iv/rounds/1")
        second = client.get("/tournaments/iv/rounds/2")

    for available in (">4 teams</a>", ">2 judges</a>", ">2 rooms</a>"):
        assert available in first.text
    for available in (">4 teams</a>", ">1 judge</a>", ">2 rooms</a>"):
        assert available in second.text
