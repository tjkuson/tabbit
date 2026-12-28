import http
from collections.abc import Mapping
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_round(client: TestClient, *, teams: int) -> None:
    """Draw a round with a debate for every four teams, and add three judges."""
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
            json={"name": "Alan Turing", "team_id": team_id, "institution_id": None},
        )
    for room in ("Room 3.204", "Room 4.209"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    for judge in ("Emmeline Pankhurst", "Ivana Horvat", "Rosalind Franklin"):
        client.post(
            "/api/v1/judges",
            json={
                "name": judge,
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _move_judge(
    client: TestClient,
    *,
    judge_id: int,
    origin: Mapping[str, object],
    destination: Mapping[str, object],
) -> None:
    client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {"judge_id": judge_id, "origin": origin, "destination": destination},
            ],
        },
    ).raise_for_status()


def _announce(
    client: TestClient,
    *,
    room_name: str,
    judges: Sequence[Mapping[str, object]],
) -> httpx2.Response:
    """Ask to record that debate 1 was announced in a room, with these judges."""
    debate = client.get("/api/v1/debates/1").json()
    return client.put(
        "/api/v1/rounds/1/draw/announcement",
        json={
            "debates": [
                {
                    "debate_id": 1,
                    "room_name": room_name,
                    "team_ids": debate["team_ids"],
                    "judges": judges,
                },
            ],
        },
    )


def _save_result(client: TestClient) -> None:
    """Save a result for debate 1 that ranks the teams by their position."""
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
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def test_draw_is_not_announced_until_somebody_says_so() -> None:
    """Drawing a round tells nobody, so there is nothing to compare the draw with."""
    with http_client() as client:
        _draw_round(client, teams=4)
        announcement = client.get("/api/v1/rounds/1/draw/announcement")
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes")

    assert announcement.status_code == http.HTTPStatus.NOT_FOUND
    assert changes.status_code == http.HTTPStatus.NOT_FOUND


def test_announcement_is_the_draw_as_people_were_told() -> None:
    """A debate can be announced before it has a chair, and nothing has changed yet."""
    room_names = {1: "Room 3.204", 2: "Room 4.209"}
    with http_client() as client:
        _draw_round(client, teams=8)
        _move_judge(
            client,
            judge_id=1,
            origin={"type": "unplaced"},
            destination={"type": "seat", "debate_id": 2, "role": "chair"},
        )
        _move_judge(
            client,
            judge_id=3,
            origin={"type": "unplaced"},
            destination={"type": "seat", "debate_id": 1, "role": "panellist"},
        )
        [first, second] = client.get(
            "/api/v1/debates", params={"tournament_id": 1}
        ).json()
        shown = {
            "debates": [
                {
                    "debate_id": 1,
                    "room_name": room_names[first["room_id"]],
                    "team_ids": first["team_ids"],
                    "judges": [{"judge_id": 3, "role": "panellist"}],
                },
                {
                    "debate_id": 2,
                    "room_name": room_names[second["room_id"]],
                    "team_ids": second["team_ids"],
                    "judges": [{"judge_id": 1, "role": "chair"}],
                },
            ],
        }
        response = client.put("/api/v1/rounds/1/draw/announcement", json=shown)
        announcement = client.get("/api/v1/rounds/1/draw/announcement").json()
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert response.json() == shown
    assert announcement == shown
    assert changes == {
        "changed_debates": [],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [],
    }


def test_changes_are_listed_until_they_are_announced() -> None:
    """A debate's new room and each judge's new place are given beside the old."""
    unplaced = {"type": "unplaced"}
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(client, judge_id=1, origin=unplaced, destination=chair)
        _move_judge(client, judge_id=3, origin=unplaced, destination=panellist)
        [announced_debate] = _announce(
            client,
            room_name="Room 3.204",
            judges=[
                {"judge_id": 1, "role": "chair"},
                {"judge_id": 3, "role": "panellist"},
            ],
        ).json()["debates"]
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 2}]},
        ).raise_for_status()
        _move_judge(client, judge_id=1, origin=chair, destination=panellist)
        _move_judge(client, judge_id=2, origin=unplaced, destination=chair)
        _move_judge(client, judge_id=3, origin=panellist, destination=unplaced)
        to_announce = client.get("/api/v1/rounds/1/draw/announcement/changes").json()
        told = _announce(
            client,
            room_name="Room 4.209",
            judges=[
                {"judge_id": 1, "role": "panellist"},
                {"judge_id": 2, "role": "chair"},
            ],
        )
        announced = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert told.status_code == http.HTTPStatus.OK
    old_room = {"room_name": "Room 3.204"}
    new_room = {"room_name": "Room 4.209"}
    assert to_announce == {
        "changed_debates": [
            {"announced": announced_debate, "now": told.json()["debates"][0]},
        ],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [
            {
                "judge_id": 1,
                "announced_place": chair | old_room,
                "place": panellist | new_room,
            },
            {
                "judge_id": 2,
                "announced_place": unplaced,
                "place": chair | new_room,
            },
            {
                "judge_id": 3,
                "announced_place": panellist | old_room,
                "place": unplaced,
            },
        ],
    }
    assert announced == {
        "changed_debates": [],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [],
    }


def test_draw_that_is_not_as_given_is_not_announced() -> None:
    """People were shown another room, so the refusal lists what they are owed."""
    with http_client() as client:
        _draw_round(client, teams=4)
        response = _announce(client, room_name="Room 4.209", judges=[])
        announcement = client.get("/api/v1/rounds/1/draw/announcement")
        debate = client.get("/api/v1/debates/1").json()

    shown = {
        "debate_id": 1,
        "room_name": "Room 4.209",
        "team_ids": debate["team_ids"],
        "judges": [],
    }
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "type": "/problems/draw-changed",
        "title": "The draw is not as the request gives it.",
        "status": http.HTTPStatus.CONFLICT,
        "changes": {
            "changed_debates": [
                {"announced": shown, "now": shown | {"room_name": "Room 3.204"}},
            ],
            "called_off_debates": [],
            "unannounced_debates": [],
            "moved_judges": [],
        },
    }
    assert announcement.status_code == http.HTTPStatus.NOT_FOUND


def test_announcement_cannot_give_a_debate_from_another_draw() -> None:
    """Debate 1 was deleted with the first draw, and the new one is debate 2."""
    with http_client() as client:
        _draw_round(client, teams=4)
        [first] = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        client.delete("/api/v1/rounds/1/draw").raise_for_status()
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": first["team_ids"],
                        "judges": [],
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debates-not-in-draw"


def test_announcement_cannot_give_a_judge_who_is_not_in_the_tournament() -> None:
    """Another tournament's judge is not one that this draw could have shown."""
    with http_client() as client:
        _draw_round(client, teams=4)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Imperial IV",
                "slug": "imperialiv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/judges",
            json={
                "name": "Ada Lovelace",
                "tournament_id": 2,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        ).raise_for_status()
        response = _announce(
            client,
            room_name="Room 3.204",
            judges=[{"judge_id": 4, "role": "chair"}],
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-not-found"
    assert response.json()["judge_ids"] == [4]


def test_debate_that_has_been_held_needs_nothing_announced() -> None:
    """A move that nobody was told about stops mattering once the result is in."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 2}]},
        ).raise_for_status()
        _save_result(client)
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert changes == {
        "changed_debates": [],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [],
    }


def test_announcement_is_what_people_were_shown_of_a_debate_that_is_over() -> None:
    """The judge joined once it had been held, and is new to them if it is held again."""
    unplaced = {"type": "unplaced"}
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _save_result(client)
        _move_judge(client, judge_id=1, origin=unplaced, destination=chair)
        response = _announce(client, room_name="Room 3.204", judges=[])
        client.delete(
            "/api/v1/debates/1/result",
            params={"revision": 1},
        ).raise_for_status()
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    [announced] = response.json()["debates"]
    [moved] = changes["moved_judges"]
    assert announced["judges"] == []
    assert moved["judge_id"] == 1


def test_announcement_only_has_positions_that_the_round_can_have() -> None:
    with http_client() as client:
        _draw_round(client, teams=4)
        response = client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": {"proposition": 1, "opposition": 2},
                        "judges": [],
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/positions-not-in-format"


def test_renamed_room_has_to_be_announced() -> None:
    """People were told the old name, so to them the debate is in another room."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.patch("/api/v1/rooms/1", json={"name": "Room 3.205"}).raise_for_status()
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    [changed] = changes["changed_debates"]
    assert changed["announced"]["room_name"] == "Room 3.204"
    assert changed["now"]["room_name"] == "Room 3.205"


def test_each_round_has_its_own_announcement() -> None:
    """What people were told about one round says nothing about the draw of another."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(
            client,
            judge_id=1,
            origin={"type": "unplaced"},
            destination={"type": "seat", "debate_id": 1, "role": "chair"},
        )
        first = _announce(
            client,
            room_name="Room 3.204",
            judges=[{"judge_id": 1, "role": "chair"}],
        )
        _save_result(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        [debate] = client.post("/api/v1/rounds/2/draw").json()
        before = client.get("/api/v1/rounds/2/draw/announcement")
        client.put(
            "/api/v1/rounds/2/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 2,
                        "room_name": "Room 3.204",
                        "team_ids": debate["team_ids"],
                        "judges": [],
                    },
                ],
            },
        ).raise_for_status()
        changes = client.get("/api/v1/rounds/2/draw/announcement/changes").json()
        earlier = client.get("/api/v1/rounds/1/draw/announcement").json()

    assert before.status_code == http.HTTPStatus.NOT_FOUND
    assert changes == {
        "changed_debates": [],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [],
    }
    assert earlier == first.json()


def test_announced_draw_can_be_deleted() -> None:
    """The announcement goes with it, so the next draw has not been announced."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        deleted = client.delete("/api/v1/rounds/1/draw")
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        announcement = client.get("/api/v1/rounds/1/draw/announcement")

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert announcement.status_code == http.HTTPStatus.NOT_FOUND


def test_judge_who_left_an_announced_debate_can_be_deleted() -> None:
    """Only a seat records who judged, so the announcement lets the judge go."""
    unplaced = {"type": "unplaced"}
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(client, judge_id=1, origin=unplaced, destination=chair)
        _announce(
            client,
            room_name="Room 3.204",
            judges=[{"judge_id": 1, "role": "chair"}],
        ).raise_for_status()
        _move_judge(client, judge_id=1, origin=chair, destination=unplaced)
        deleted = client.delete("/api/v1/judges/1")
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert changes == {
        "changed_debates": [],
        "called_off_debates": [],
        "unannounced_debates": [],
        "moved_judges": [],
    }


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 1, "opposition": 2},
                    "judges": [],
                },
                {
                    "debate_id": 1,
                    "room_name": "Room 4.209",
                    "team_ids": {"proposition": 3, "opposition": 4},
                    "judges": [],
                },
            ],
            id="debate in two rooms",
        ),
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 1, "opposition": 2},
                    "judges": [{"judge_id": 1, "role": "chair"}],
                },
                {
                    "debate_id": 2,
                    "room_name": "Room 4.209",
                    "team_ids": {"proposition": 3, "opposition": 4},
                    "judges": [{"judge_id": 1, "role": "panellist"}],
                },
            ],
            id="judge on two debates",
        ),
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 1, "opposition": 2},
                    "judges": [],
                },
                {
                    "debate_id": 2,
                    "room_name": "Room 4.209",
                    "team_ids": {"proposition": 3, "opposition": 1},
                    "judges": [],
                },
            ],
            id="team in two debates",
        ),
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 1, "opposition": 2},
                    "judges": [],
                },
                {
                    "debate_id": 2,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 3, "opposition": 4},
                    "judges": [],
                },
            ],
            id="room with two debates",
        ),
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "team_ids": {"proposition": 1, "opposition": 2},
                    "judges": [
                        {"judge_id": 1, "role": "chair"},
                        {"judge_id": 2, "role": "chair"},
                    ],
                },
            ],
            id="debate with two chairs",
        ),
    ],
)
def test_announcement_that_no_draw_could_have_is_invalid(
    debates: Sequence[Mapping[str, object]],
) -> None:
    with http_client() as client:
        response = client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={"debates": debates},
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "debates"]


def test_round_without_a_draw_cannot_be_announced() -> None:
    """There is nothing to tell people until the round is drawn."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={"debates": []},
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_edited_teams_are_listed_until_they_are_announced() -> None:
    """People were told that team 5, which joins after the draw, was not in it."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.post("/api/v1/teams", json={"name": "Swing", "tournament_id": 1})
        announced = client.get("/api/v1/debates/1").json()["team_ids"]
        edited = announced | {"opening_government": 5}
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={"debates": [{"debate_id": 1, "revision": 0, "team_ids": edited}]},
        ).raise_for_status()
        to_announce = client.get("/api/v1/rounds/1/draw/announcement/changes").json()
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        after = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    [changed] = to_announce["changed_debates"]
    assert changed["announced"]["team_ids"] == announced
    assert changed["now"]["team_ids"] == edited
    assert after["changed_debates"] == []


def test_announcement_cannot_give_a_debate_an_unknown_team() -> None:
    """The tournament has teams 1 to 4."""
    with http_client() as client:
        _draw_round(client, teams=4)
        response = client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": {
                            "opening_government": 1,
                            "opening_opposition": 2,
                            "closing_government": 3,
                            "closing_opposition": 99,
                        },
                        "judges": [],
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/teams-not-found"
    assert response.json()["team_ids"] == [99]
