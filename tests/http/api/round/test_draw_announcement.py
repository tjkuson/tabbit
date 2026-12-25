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
        json={"name": "Manchester IV", "slug": "manchesteriv"},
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
    return client.put(
        "/api/v1/rounds/1/draw/announcement",
        json={
            "debates": [{"debate_id": 1, "room_name": room_name, "judges": judges}],
        },
    )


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
        position: [{"speaker_id": team_id, "points": points[position]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/ballot",
        json={"type": "preliminary", "revision": 0, "speeches": speeches},
    ).raise_for_status()


def test_draw_is_not_announced_until_somebody_says_so() -> None:
    """Drawing a round tells nobody, so there is nothing to compare the draw with."""
    with http_client() as client:
        _draw_round(client, teams=4)
        announcement = client.get("/api/v1/rounds/1/draw/announcement")
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes")
        told = client.patch(
            "/api/v1/rounds/1/draw/announcement",
            json={"moved_debates": [], "moved_judges": []},
        )

    assert announcement.status_code == http.HTTPStatus.NOT_FOUND
    assert changes.status_code == http.HTTPStatus.NOT_FOUND
    assert told.status_code == http.HTTPStatus.NOT_FOUND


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
        [first, second] = client.get("/api/v1/debates").json()
        shown = {
            "debates": [
                {
                    "debate_id": 1,
                    "room_name": room_names[first["room_id"]],
                    "judges": [{"judge_id": 3, "role": "panellist"}],
                },
                {
                    "debate_id": 2,
                    "room_name": room_names[second["room_id"]],
                    "judges": [{"judge_id": 1, "role": "chair"}],
                },
            ],
        }
        response = client.put("/api/v1/rounds/1/draw/announcement", json=shown)
        announcement = client.get("/api/v1/rounds/1/draw/announcement").json()
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert announcement == shown
    assert changes == {"moved_debates": [], "moved_judges": []}


def test_changes_are_listed_until_they_are_announced() -> None:
    """A debate's new room and each judge's new place are given beside the old."""
    unplaced = {"type": "unplaced"}
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(client, judge_id=1, origin=unplaced, destination=chair)
        _move_judge(client, judge_id=3, origin=unplaced, destination=panellist)
        _announce(
            client,
            room_name="Room 3.204",
            judges=[
                {"judge_id": 1, "role": "chair"},
                {"judge_id": 3, "role": "panellist"},
            ],
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 2}]},
        ).raise_for_status()
        _move_judge(client, judge_id=1, origin=chair, destination=panellist)
        _move_judge(client, judge_id=2, origin=unplaced, destination=chair)
        _move_judge(client, judge_id=3, origin=panellist, destination=unplaced)
        to_announce = client.get("/api/v1/rounds/1/draw/announcement/changes").json()
        told = client.patch("/api/v1/rounds/1/draw/announcement", json=to_announce)
        announced = client.get("/api/v1/rounds/1/draw/announcement/changes").json()
        announcement = client.get("/api/v1/rounds/1/draw/announcement").json()

    assert told.status_code == http.HTTPStatus.NO_CONTENT
    assert to_announce == {
        "moved_debates": [
            {
                "debate_id": 1,
                "announced_room_name": "Room 3.204",
                "room_name": "Room 4.209",
            },
        ],
        "moved_judges": [
            {"judge_id": 1, "announced_place": chair, "place": panellist},
            {"judge_id": 2, "announced_place": unplaced, "place": chair},
            {"judge_id": 3, "announced_place": panellist, "place": unplaced},
        ],
    }
    assert announced == {"moved_debates": [], "moved_judges": []}
    assert announcement == {
        "debates": [
            {
                "debate_id": 1,
                "room_name": "Room 4.209",
                "judges": [
                    {"judge_id": 1, "role": "panellist"},
                    {"judge_id": 2, "role": "chair"},
                ],
            },
        ],
    }


def test_changes_that_are_out_of_date_are_not_announced() -> None:
    """Changes listed before somebody else's announcement no longer match the draw."""
    unplaced = {"type": "unplaced"}
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 2}]},
        ).raise_for_status()
        listed = client.get("/api/v1/rounds/1/draw/announcement/changes").json()
        _move_judge(client, judge_id=1, origin=unplaced, destination=chair)
        _announce(
            client,
            room_name="Room 4.209",
            judges=[{"judge_id": 1, "role": "chair"}],
        ).raise_for_status()
        _move_judge(client, judge_id=1, origin=chair, destination=unplaced)
        response = client.patch("/api/v1/rounds/1/draw/announcement", json=listed)
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    current = {
        "moved_debates": [],
        "moved_judges": [{"judge_id": 1, "announced_place": chair, "place": unplaced}],
    }
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "type": "/problems/changes-out-of-date",
        "title": "These are not the changes since the draw was announced.",
        "status": http.HTTPStatus.CONFLICT,
        "changes": current,
    }
    assert changes == current


@pytest.mark.parametrize(
    ("room_name", "judges", "changes"),
    [
        pytest.param(
            "Room 4.209",
            [{"judge_id": 1, "role": "chair"}],
            {
                "moved_debates": [
                    {
                        "debate_id": 1,
                        "announced_room_name": "Room 4.209",
                        "room_name": "Room 3.204",
                    },
                ],
                "moved_judges": [],
            },
            id="in another room",
        ),
        pytest.param(
            "Room 3.204",
            [{"judge_id": 1, "role": "panellist"}],
            {
                "moved_debates": [],
                "moved_judges": [
                    {
                        "judge_id": 1,
                        "announced_place": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "panellist",
                        },
                        "place": {"type": "seat", "debate_id": 1, "role": "chair"},
                    },
                ],
            },
            id="with its judge in another role",
        ),
    ],
)
def test_draw_that_is_not_as_given_is_not_announced(
    room_name: str,
    judges: Sequence[Mapping[str, object]],
    changes: Mapping[str, object],
) -> None:
    """People were shown something else, so the refusal lists what they are owed."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(
            client,
            judge_id=1,
            origin={"type": "unplaced"},
            destination={"type": "seat", "debate_id": 1, "role": "chair"},
        )
        response = _announce(client, room_name=room_name, judges=judges)
        announcement = client.get("/api/v1/rounds/1/draw/announcement")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "type": "/problems/draw-changed",
        "title": "The draw is not as the request gives it.",
        "status": http.HTTPStatus.CONFLICT,
        "changes": changes,
    }
    assert announcement.status_code == http.HTTPStatus.NOT_FOUND


def test_announcement_has_to_give_every_debate_in_the_draw() -> None:
    """One that leaves a debate out is not of this draw, so it cannot be compared."""
    with http_client() as client:
        _draw_round(client, teams=8)
        response = _announce(client, room_name="Room 3.204", judges=[])

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debates-not-in-draw"


def test_announcement_cannot_give_a_judge_who_is_not_in_the_tournament() -> None:
    """Another tournament's judge is not one that this draw could have shown."""
    with http_client() as client:
        _draw_round(client, teams=4)
        client.post(
            "/api/v1/tournaments",
            json={"name": "Imperial IV", "slug": "imperialiv"},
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
    """A move that nobody was told about stops mattering once the ballot is in."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 2}]},
        ).raise_for_status()
        _save_ballot(client)
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert changes == {"moved_debates": [], "moved_judges": []}


def test_draw_shown_before_a_held_debate_changed_can_be_announced() -> None:
    """Nobody has to be told about a debate that is over, so the draw is recorded."""
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        _save_ballot(client)
        _move_judge(client, judge_id=1, origin={"type": "unplaced"}, destination=chair)
        response = _announce(client, room_name="Room 3.204", judges=[])
        announcement = client.get("/api/v1/rounds/1/draw/announcement").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert announcement == {
        "debates": [
            {
                "debate_id": 1,
                "room_name": "Room 3.204",
                "judges": [{"judge_id": 1, "role": "chair"}],
            },
        ],
    }


def test_renamed_room_has_to_be_announced() -> None:
    """People were told the old name, so to them the debate is in another room."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _announce(client, room_name="Room 3.204", judges=[]).raise_for_status()
        client.patch("/api/v1/rooms/1", json={"name": "Room 3.205"}).raise_for_status()
        changes = client.get("/api/v1/rounds/1/draw/announcement/changes").json()

    assert changes["moved_debates"] == [
        {
            "debate_id": 1,
            "announced_room_name": "Room 3.204",
            "room_name": "Room 3.205",
        },
    ]


def test_each_round_has_its_own_announcement() -> None:
    """What people were told about one round says nothing about the draw of another."""
    first = {
        "debates": [
            {
                "debate_id": 1,
                "room_name": "Room 3.204",
                "judges": [{"judge_id": 1, "role": "chair"}],
            },
        ],
    }
    second = {"debates": [{"debate_id": 2, "room_name": "Room 3.204", "judges": []}]}
    with http_client() as client:
        _draw_round(client, teams=4)
        _move_judge(
            client,
            judge_id=1,
            origin={"type": "unplaced"},
            destination={"type": "seat", "debate_id": 1, "role": "chair"},
        )
        client.put("/api/v1/rounds/1/draw/announcement", json=first).raise_for_status()
        _save_ballot(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        before = client.get("/api/v1/rounds/2/draw/announcement")
        client.put("/api/v1/rounds/2/draw/announcement", json=second).raise_for_status()
        changes = client.get("/api/v1/rounds/2/draw/announcement/changes").json()
        earlier = client.get("/api/v1/rounds/1/draw/announcement").json()

    assert before.status_code == http.HTTPStatus.NOT_FOUND
    assert changes == {"moved_debates": [], "moved_judges": []}
    assert earlier == first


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
    assert changes == {"moved_debates": [], "moved_judges": []}


@pytest.mark.parametrize(
    "debates",
    [
        pytest.param(
            [
                {"debate_id": 1, "room_name": "Room 3.204", "judges": []},
                {"debate_id": 1, "room_name": "Room 4.209", "judges": []},
            ],
            id="debate in two rooms",
        ),
        pytest.param(
            [
                {
                    "debate_id": 1,
                    "room_name": "Room 3.204",
                    "judges": [{"judge_id": 1, "role": "chair"}],
                },
                {
                    "debate_id": 2,
                    "room_name": "Room 4.209",
                    "judges": [{"judge_id": 1, "role": "panellist"}],
                },
            ],
            id="judge on two debates",
        ),
    ],
)
def test_announcement_cannot_put_anything_in_two_places(
    debates: Sequence[Mapping[str, object]],
) -> None:
    """A request that gives a debate or a judge twice is invalid."""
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
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = _announce(client, room_name="Room 3.204", judges=[])

    assert response.status_code == http.HTTPStatus.NOT_FOUND
