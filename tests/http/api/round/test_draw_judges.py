import http

import httpx2
import pytest
from fastapi.testclient import TestClient
from inline_snapshot import snapshot

from tabbit.testing import http_client


def _draw_one_debate(client: TestClient) -> None:
    """Draw a round with one debate, in which each team has one speaker."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post("/api/v1/institutions", json={"name": "Manchester", "tournament_id": 1})
    client.post("/api/v1/institutions", json={"name": "Imperial", "tournament_id": 1})
    client.post(
        "/api/v1/conflict-kinds",
        json={"name": "Coach", "level": "never", "tournament_id": 1},
    )
    for team_id, team, speaker, institution_id in (
        (1, "Manchester A", "Alan Turing", 1),
        (2, "Imperial A", "Ada Lovelace", 2),
        (3, "Oxford A", "Dorothy Hodgkin", None),
        (4, "Zagreb A", "Milka Trnina", None),
    ):
        client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.post(
            "/api/v1/speakers",
            json={
                "name": speaker,
                "team_id": team_id,
                "institution_id": institution_id,
            },
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _draw_two_debates(client: TestClient) -> None:
    """Draw a round with two debates. Nobody in them has an institution."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in range(1, 9):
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
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _add_judge(client: TestClient, name: str, *, institution_id: int | None) -> None:
    client.post(
        "/api/v1/judges",
        json={
            "name": name,
            "tournament_id": 1,
            "institution_id": institution_id,
            "highest_role": "chair",
            "base_score": 8,
        },
    ).raise_for_status()


def _put_on_debate(
    client: TestClient,
    *,
    judge_id: int,
    debate_id: int,
    role: str,
) -> httpx2.Response:
    """Ask to move a judge from no debate to one in round 1, accepting no conflicts."""
    return client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": judge_id,
                    "origin": {"type": "unplaced"},
                    "destination": {
                        "type": "seat",
                        "debate_id": debate_id,
                        "role": role,
                    },
                },
            ],
        },
    )


def _put_on_debate_with_conflicts(client: TestClient) -> httpx2.Response:
    """Ask to make judge 1 the chair of debate 1, accepting a conflict of each kind.

    The judge has to be from Manchester, as speaker 1 is.
    """
    client.post(
        "/api/v1/recorded-conflicts",
        json={
            "kind_id": 1,
            "between": {
                "type": "judge_and_institution",
                "judge_id": 1,
                "institution_id": 2,
            },
        },
    ).raise_for_status()
    client.post(
        "/api/v1/recorded-conflicts",
        json={
            "kind_id": 1,
            "between": {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 3},
        },
    ).raise_for_status()
    client.post(
        "/api/v1/recorded-conflicts",
        json={
            "kind_id": 1,
            "between": {
                "type": "speaker_and_institution",
                "speaker_id": 4,
                "institution_id": 1,
            },
        },
    ).raise_for_status()
    return client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": 1,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
                    "accepting": [
                        {
                            "type": "with_speaker",
                            "speaker_id": 1,
                            "level": "never",
                            "reason": {"type": "same_institution", "institution_id": 1},
                        },
                        {
                            "type": "with_speaker",
                            "speaker_id": 2,
                            "level": "never",
                            "reason": {
                                "type": "judge_institution_conflict",
                                "institution_id": 2,
                                "kind_id": 1,
                            },
                        },
                        {
                            "type": "with_speaker",
                            "speaker_id": 3,
                            "level": "never",
                            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                        },
                        {
                            "type": "with_speaker",
                            "speaker_id": 4,
                            "level": "never",
                            "reason": {
                                "type": "speaker_institution_conflict",
                                "institution_id": 1,
                                "kind_id": 1,
                            },
                        },
                    ],
                },
            ],
        },
    )


def _put_judges_with_a_conflict_on_debate(client: TestClient) -> None:
    """Make judge 1 the chair of debate 1, then judge 2 a panellist on it."""
    client.post(
        "/api/v1/recorded-conflicts",
        json={
            "kind_id": 1,
            "between": {"type": "judge_and_judge", "judge_ids": [1, 2]},
        },
    ).raise_for_status()
    _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
    client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": 2,
                    "origin": {"type": "unplaced"},
                    "destination": {
                        "type": "seat",
                        "debate_id": 1,
                        "role": "panellist",
                    },
                    "accepting": [
                        {
                            "type": "with_judge",
                            "other_judge_id": 1,
                            "level": "never",
                            "reason": {"type": "judge_judge_conflict", "kind_id": 1},
                        },
                    ],
                },
            ],
        },
    ).raise_for_status()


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


def test_judges_are_listed_with_their_places_and_conflicts() -> None:
    """Every judge in the tournament is listed, whether they are on a debate or not."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        _add_judge(client, "Mary Somerville", institution_id=None)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        )
        moved = _put_on_debate_with_conflicts(client)
        listed = client.get("/api/v1/rounds/1/draw/judges")

    assert moved.status_code == http.HTTPStatus.OK
    assert moved.json() == listed.json()
    assert listed.json() == snapshot(
        [
            {
                "judge_id": 1,
                "availability": "available",
                "score": 8,
                "place": {"type": "seat", "debate_id": 1, "role": "chair"},
                "accepted_conflicts": [
                    {
                        "type": "with_speaker",
                        "judge_id": 1,
                        "speaker_id": 1,
                        "team_id": 1,
                        "level": "never",
                        "reason": {"type": "same_institution", "institution_id": 1},
                    },
                    {
                        "type": "with_speaker",
                        "judge_id": 1,
                        "speaker_id": 2,
                        "team_id": 2,
                        "level": "never",
                        "reason": {
                            "type": "judge_institution_conflict",
                            "institution_id": 2,
                            "kind_id": 1,
                        },
                    },
                    {
                        "type": "with_speaker",
                        "judge_id": 1,
                        "speaker_id": 3,
                        "team_id": 3,
                        "level": "never",
                        "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                    },
                    {
                        "type": "with_speaker",
                        "judge_id": 1,
                        "speaker_id": 4,
                        "team_id": 4,
                        "level": "never",
                        "reason": {
                            "type": "speaker_institution_conflict",
                            "institution_id": 1,
                            "kind_id": 1,
                        },
                    },
                ],
                "unaccepted_conflicts": [],
            },
            {
                "judge_id": 2,
                "availability": "unavailable",
                "score": 8,
                "place": {"type": "unplaced"},
                "accepted_conflicts": [],
                "unaccepted_conflicts": [],
            },
        ]
    )


def test_two_judges_swap_debates() -> None:
    """Judges move at the same time, so each can take the seat that the other leaves."""
    with http_client() as client:
        _draw_two_debates(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        _put_on_debate(client, judge_id=2, debate_id=2, role="chair").raise_for_status()
        first = {"type": "seat", "debate_id": 1, "role": "chair"}
        second = {"type": "seat", "debate_id": 2, "role": "chair"}
        swapped = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {"judge_id": 1, "origin": first, "destination": second},
                    {"judge_id": 2, "origin": second, "destination": first},
                ],
            },
        )

    places = {judge["judge_id"]: judge["place"] for judge in swapped.json()}
    assert swapped.status_code == http.HTTPStatus.OK
    assert places == {1: second, 2: first}


def test_panellist_takes_over_from_the_chair_in_one_request() -> None:
    """A debate never has two chairs, even between the two changes of role."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_on_debate(
            client,
            judge_id=1,
            debate_id=1,
            role="panellist",
        ).raise_for_status()
        _put_on_debate(client, judge_id=2, debate_id=1, role="chair").raise_for_status()
        chair = {"type": "seat", "debate_id": 1, "role": "chair"}
        panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
        changed = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {"judge_id": 1, "origin": panellist, "destination": chair},
                    {"judge_id": 2, "origin": chair, "destination": panellist},
                ],
            },
        )

    places = {judge["judge_id"]: judge["place"] for judge in changed.json()}
    assert changed.status_code == http.HTTPStatus.OK
    assert places == {1: chair, 2: panellist}


def test_judge_has_a_place_in_each_round() -> None:
    """Moving a judge in one round leaves them where they are in another."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        _save_result(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        unplaced = {"type": "unplaced"}
        panellist = {"type": "seat", "debate_id": 2, "role": "panellist"}
        trainee = {"type": "seat", "debate_id": 2, "role": "trainee"}
        for origin, destination in (
            (unplaced, panellist),
            (panellist, trainee),
            (trainee, unplaced),
        ):
            client.patch(
                "/api/v1/rounds/2/draw/judges",
                json={
                    "moves": [
                        {"judge_id": 1, "origin": origin, "destination": destination},
                    ],
                },
            ).raise_for_status()
        [in_first_round] = client.get("/api/v1/rounds/1/draw/judges").json()
        [in_second_round] = client.get("/api/v1/rounds/2/draw/judges").json()

    assert in_first_round["place"] == {"type": "seat", "debate_id": 1, "role": "chair"}
    assert in_second_round["place"] == unplaced


def test_judge_has_a_score_in_each_round() -> None:
    """A score that changes after round 1 is not the one that they had in it."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _save_result(client)
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 3})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        [in_first_round] = client.get("/api/v1/rounds/1/draw/judges").json()
        [in_second_round] = client.get("/api/v1/rounds/2/draw/judges").json()

    assert in_first_round["score"] == 8
    assert in_second_round["score"] == 3


def test_move_from_where_the_judge_no_longer_is_changes_nothing() -> None:
    """An out-of-date page cannot undo a move that somebody else has made."""
    with http_client() as client:
        _draw_two_debates(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        response = _put_on_debate(client, judge_id=1, debate_id=2, role="chair")
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    seat = {"type": "seat", "debate_id": 1, "role": "chair"}
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-elsewhere"
    assert response.json()["places"] == [{"judge_id": 1, "place": seat}]
    assert judge["place"] == seat


def test_no_judge_moves_if_one_of_them_cannot() -> None:
    """A second chair is refused, and the first is not put on the debate either."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        chair = {"type": "seat", "debate_id": 1, "role": "chair"}
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": chair,
                    },
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": chair,
                    },
                ],
            },
        )
        judges = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/chair-taken"
    assert response.json()["debate_ids"] == [1]
    assert [judge["place"] for judge in judges] == [{"type": "unplaced"}] * 2


def test_judge_joins_a_debate_only_if_every_conflict_is_accepted() -> None:
    """The refusal lists every conflict, so that all can be shown and accepted."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": 3,
                },
            },
        ).raise_for_status()
        same_institution = {
            "type": "with_speaker",
            "speaker_id": 1,
            "level": "never",
            "reason": {"type": "same_institution", "institution_id": 1},
        }
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                        "accepting": [same_institution],
                    },
                ],
            },
        )
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/conflicts-not-accepted"
    assert response.json()["conflicts"] == [
        {
            "type": "with_speaker",
            "judge_id": 1,
            "speaker_id": 1,
            "team_id": 1,
            "level": "never",
            "reason": {"type": "same_institution", "institution_id": 1},
        },
        {
            "type": "with_speaker",
            "judge_id": 1,
            "speaker_id": 3,
            "team_id": 3,
            "level": "never",
            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
        },
    ]
    assert judge["place"] == {"type": "unplaced"}


def test_judge_does_not_join_a_debate_by_accepting_a_conflict_of_another() -> None:
    """A request that is out of date about a judge's conflicts moves nobody."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                        "accepting": [
                            {
                                "type": "with_speaker",
                                "speaker_id": 1,
                                "level": "never",
                                "reason": {
                                    "type": "same_institution",
                                    "institution_id": 1,
                                },
                            },
                        ],
                    },
                ],
            },
        )
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/conflicts-not-found"
    assert response.json()["judge_ids"] == [1]
    assert judge["place"] == {"type": "unplaced"}


def test_judge_whose_conflicts_were_accepted_can_leave_their_debate() -> None:
    """What was accepted for a seat goes with it, whichever kind of conflict it was."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        _put_on_debate_with_conflicts(client).raise_for_status()
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "seat", "debate_id": 1, "role": "chair"},
                        "destination": {"type": "unplaced"},
                    },
                ],
            },
        )

    [judge] = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert judge["place"] == {"type": "unplaced"}
    assert judge["accepted_conflicts"] == []


def test_recorded_conflict_that_was_accepted_can_be_deleted() -> None:
    """Having been accepted for a seat does not keep a conflict that was a mistake."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        _put_on_debate_with_conflicts(client).raise_for_status()
        with_institution = client.delete("/api/v1/recorded-conflicts/1")
        with_speaker = client.delete("/api/v1/recorded-conflicts/2")
        of_speaker = client.delete("/api/v1/recorded-conflicts/3")
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert with_institution.status_code == http.HTTPStatus.NO_CONTENT
    assert with_speaker.status_code == http.HTTPStatus.NO_CONTENT
    assert of_speaker.status_code == http.HTTPStatus.NO_CONTENT
    assert [conflict["speaker_id"] for conflict in judge["accepted_conflicts"]] == [1]


def test_judge_joins_a_judge_they_have_a_conflict_with_only_if_it_is_accepted() -> None:
    """The judge who is already on the debate is not asked."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [1, 2]},
            },
        ).raise_for_status()
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        response = _put_on_debate(client, judge_id=2, debate_id=1, role="panellist")
        places = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/conflicts-not-accepted"
    assert response.json()["conflicts"] == [
        {
            "type": "with_judge",
            "judge_id": 2,
            "other_judge_id": 1,
            "level": "never",
            "reason": {"type": "judge_judge_conflict", "kind_id": 1},
        },
    ]
    assert [judge["place"]["type"] for judge in places] == ["seat", "unplaced"]


def test_conflict_between_judges_is_accepted_for_both_of_them() -> None:
    """Each of them has the conflict, and one acceptance covers the pair."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_judges_with_a_conflict_on_debate(client)
        chair, panellist = client.get("/api/v1/rounds/1/draw/judges").json()

    reason = {"type": "judge_judge_conflict", "kind_id": 1}
    assert chair["accepted_conflicts"] == [
        {
            "type": "with_judge",
            "judge_id": 1,
            "other_judge_id": 2,
            "level": "never",
            "reason": reason,
        },
    ]
    assert panellist["accepted_conflicts"] == [
        {
            "type": "with_judge",
            "judge_id": 2,
            "other_judge_id": 1,
            "level": "never",
            "reason": reason,
        },
    ]
    assert chair["unaccepted_conflicts"] == []
    assert panellist["unaccepted_conflicts"] == []


def test_judges_with_a_conflict_join_a_debate_in_one_request() -> None:
    """Neither was there first, so each of them accepts the conflict with the other."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [1, 2]},
            },
        ).raise_for_status()
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                        "accepting": [
                            {
                                "type": "with_judge",
                                "other_judge_id": 2,
                                "level": "never",
                                "reason": {
                                    "type": "judge_judge_conflict",
                                    "kind_id": 1,
                                },
                            },
                        ],
                    },
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "panellist",
                        },
                        "accepting": [
                            {
                                "type": "with_judge",
                                "other_judge_id": 1,
                                "level": "never",
                                "reason": {
                                    "type": "judge_judge_conflict",
                                    "kind_id": 1,
                                },
                            },
                        ],
                    },
                ],
            },
        )

    chair, panellist = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert len(chair["accepted_conflicts"]) == 1
    assert len(panellist["accepted_conflicts"]) == 1
    assert chair["unaccepted_conflicts"] == []
    assert panellist["unaccepted_conflicts"] == []


def test_judges_who_share_an_institution_sit_together_once_it_is_accepted() -> None:
    """What the second judge to join accepts is for the pair."""
    with_chair = {
        "type": "with_judge",
        "other_judge_id": 1,
        "level": "avoid",
        "reason": {"type": "shared_institution", "institution_id": 1},
    }
    with http_client() as client:
        _draw_two_debates(client)
        client.post(
            "/api/v1/institutions",
            json={"name": "Manchester", "tournament_id": 1},
        )
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        _add_judge(client, "Mary Somerville", institution_id=1)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        refused = _put_on_debate(client, judge_id=2, debate_id=1, role="panellist")
        accepted = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "panellist",
                        },
                        "accepting": [with_chair],
                    },
                ],
            },
        )

    chair, panellist = accepted.json()
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["conflicts"] == [
        {
            "type": "with_judge",
            "judge_id": 2,
            "other_judge_id": 1,
            "level": "avoid",
            "reason": {"type": "shared_institution", "institution_id": 1},
        },
    ]
    assert accepted.status_code == http.HTTPStatus.OK
    assert chair["accepted_conflicts"] == [
        {
            "type": "with_judge",
            "judge_id": 1,
            "other_judge_id": 2,
            "level": "avoid",
            "reason": {"type": "shared_institution", "institution_id": 1},
        },
    ]
    assert panellist["accepted_conflicts"] == refused.json()["conflicts"]
    assert panellist["unaccepted_conflicts"] == []


def test_judge_whose_conflict_with_another_judge_was_accepted_can_leave() -> None:
    """What was accepted for the two of them goes when either leaves the debate."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_judges_with_a_conflict_on_debate(client)
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "seat", "debate_id": 1, "role": "chair"},
                        "destination": {"type": "unplaced"},
                    },
                ],
            },
        )

    chair, panellist = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert chair["place"] == {"type": "unplaced"}
    assert panellist["accepted_conflicts"] == []
    assert panellist["unaccepted_conflicts"] == []


def test_conflict_between_judges_that_was_accepted_can_be_deleted() -> None:
    """Having been accepted for a debate does not keep a conflict that was a mistake."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_judges_with_a_conflict_on_debate(client)
        response = client.delete("/api/v1/recorded-conflicts/1")
        places = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert [judge["accepted_conflicts"] for judge in places] == [[], []]


def test_unavailable_judge_cannot_join_a_debate_that_is_still_to_be_held() -> None:
    """The refusal names the judge, who has to be made available first."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        ).raise_for_status()
        response = _put_on_debate(client, judge_id=1, debate_id=1, role="chair")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-unavailable"
    assert response.json()["judge_ids"] == [1]


def test_unavailable_judge_can_join_a_debate_that_has_been_held() -> None:
    """Its panel records who judged, whatever the judge's availability says now."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        ).raise_for_status()
        _save_result(client)
        response = _put_on_debate(client, judge_id=1, debate_id=1, role="chair")

    [judge] = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert judge["place"] == {"type": "seat", "debate_id": 1, "role": "chair"}


def test_judge_who_is_unavailable_for_another_round_can_join_a_debate() -> None:
    """A judge is available round by round."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        ).raise_for_status()
        response = _put_on_debate(client, judge_id=1, debate_id=1, role="chair")

    [judge] = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert judge["availability"] == "available"


def test_judge_from_another_tournament_cannot_join_a_debate() -> None:
    """The refusal names the judge, who is not one of this tournament's."""
    with http_client() as client:
        _draw_one_debate(client)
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
                "name": "Emmeline Pankhurst",
                "tournament_id": 2,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        ).raise_for_status()
        response = _put_on_debate(client, judge_id=1, debate_id=1, role="chair")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-not-found"
    assert response.json()["judge_ids"] == [1]


def test_judge_cannot_join_a_debate_that_is_not_in_the_draw() -> None:
    """A debate ID that the round's draw does not have is refused."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        response = _put_on_debate(client, judge_id=1, debate_id=2, role="chair")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debates-not-in-draw"


@pytest.mark.parametrize(
    ("moves", "loc"),
    [
        pytest.param(
            [
                {
                    "judge_id": 1,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "unplaced"},
                },
            ],
            ["body", "moves", 0],
            id="judge goes nowhere",
        ),
        pytest.param(
            [
                {
                    "judge_id": 1,
                    "origin": {"type": "seat", "debate_id": 1, "role": "chair"},
                    "destination": {"type": "unplaced"},
                    "accepting": [
                        {
                            "type": "with_speaker",
                            "speaker_id": 1,
                            "level": "never",
                            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                        },
                    ],
                },
            ],
            ["body", "moves", 0],
            id="judge accepts a conflict without joining a debate",
        ),
        pytest.param(
            [
                {
                    "judge_id": 1,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
                },
                {
                    "judge_id": 1,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 2, "role": "chair"},
                },
            ],
            ["body", "moves"],
            id="judge makes two moves",
        ),
    ],
)
def test_moves_that_can_never_be_made_are_invalid(
    moves: list[dict[str, object]],
    loc: list[str | int],
) -> None:
    """They are refused whatever the round is like, and the error says where."""
    with http_client() as client:
        response = client.patch("/api/v1/rounds/1/draw/judges", json={"moves": moves})

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == loc


def test_accepted_conflict_stays_accepted_when_the_judge_changes_role() -> None:
    """A promotion keeps the seat, and what was accepted for it."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
        chair = {"type": "seat", "debate_id": 1, "role": "chair"}
        same_institution = {
            "type": "with_speaker",
            "speaker_id": 1,
            "level": "never",
            "reason": {"type": "same_institution", "institution_id": 1},
        }
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": panellist,
                        "accepting": [same_institution],
                    },
                ],
            },
        ).raise_for_status()
        promoted = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [{"judge_id": 1, "origin": panellist, "destination": chair}]
            },
        )

    [judge] = promoted.json()
    assert promoted.status_code == http.HTTPStatus.OK
    assert judge["place"] == chair
    assert [conflict["speaker_id"] for conflict in judge["accepted_conflicts"]] == [1]
    assert judge["unaccepted_conflicts"] == []


def test_conflict_recorded_after_the_judge_was_placed_stands_out() -> None:
    """It is listed apart from the accepted ones until it is accepted for the seat."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": 3,
                },
            },
        ).raise_for_status()
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": 4,
                },
            },
        ).raise_for_status()
        [before] = client.get("/api/v1/rounds/1/draw/judges").json()
        with_third_speaker = {
            "type": "with_speaker",
            "speaker_id": 3,
            "level": "never",
            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
        }
        response = client.post(
            "/api/v1/debates/1/judges/1/accepted-conflicts",
            json={"conflicts": [with_third_speaker]},
        )
        [after] = client.get("/api/v1/rounds/1/draw/judges").json()

    unaccepted_before = [
        conflict["speaker_id"] for conflict in before["unaccepted_conflicts"]
    ]
    accepted = [conflict["speaker_id"] for conflict in after["accepted_conflicts"]]
    unaccepted = [conflict["speaker_id"] for conflict in after["unaccepted_conflicts"]]
    assert unaccepted_before == [3, 4]
    assert before["accepted_conflicts"] == []
    assert response.status_code == http.HTTPStatus.OK
    assert accepted == [3]
    assert unaccepted == [4]


def test_conflict_between_seated_judges_is_accepted_through_either_seat() -> None:
    """Recorded after they were placed, it stands out for both until it is accepted."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _add_judge(client, "Mary Somerville", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        _put_on_debate(
            client,
            judge_id=2,
            debate_id=1,
            role="panellist",
        ).raise_for_status()
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [1, 2]},
            },
        ).raise_for_status()
        before = client.get("/api/v1/rounds/1/draw/judges").json()
        response = client.post(
            "/api/v1/debates/1/judges/2/accepted-conflicts",
            json={
                "conflicts": [
                    {
                        "type": "with_judge",
                        "other_judge_id": 1,
                        "level": "never",
                        "reason": {"type": "judge_judge_conflict", "kind_id": 1},
                    },
                ],
            },
        )
        after = client.get("/api/v1/rounds/1/draw/judges").json()

    unaccepted_before = [
        conflict["other_judge_id"]
        for judge in before
        for conflict in judge["unaccepted_conflicts"]
    ]
    accepted = [
        conflict["other_judge_id"]
        for judge in after
        for conflict in judge["accepted_conflicts"]
    ]
    assert unaccepted_before == [2, 1]
    assert response.status_code == http.HTTPStatus.OK
    assert accepted == [2, 1]
    assert [judge["unaccepted_conflicts"] for judge in after] == [[], []]


def test_conflict_that_has_got_worse_has_to_be_accepted_again() -> None:
    """What was accepted is the conflict as it was, not whatever it becomes."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        client.patch("/api/v1/tournaments/1", json={"same_institution_rule": "avoid"})
        same_institution = {"type": "same_institution", "institution_id": 1}
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                        "accepting": [
                            {
                                "type": "with_speaker",
                                "speaker_id": 1,
                                "level": "avoid",
                                "reason": same_institution,
                            },
                        ],
                    },
                ],
            },
        ).raise_for_status()
        client.patch("/api/v1/tournaments/1", json={"same_institution_rule": "never"})
        [worse] = client.get("/api/v1/rounds/1/draw/judges").json()
        client.post(
            "/api/v1/debates/1/judges/1/accepted-conflicts",
            json={
                "conflicts": [
                    {
                        "type": "with_speaker",
                        "speaker_id": 1,
                        "level": "never",
                        "reason": same_institution,
                    },
                ],
            },
        ).raise_for_status()
        [accepted_again] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert worse["accepted_conflicts"] == []
    assert [conflict["level"] for conflict in worse["unaccepted_conflicts"]] == [
        "never"
    ]
    assert accepted_again["accepted_conflicts"] == worse["unaccepted_conflicts"]
    assert accepted_again["unaccepted_conflicts"] == []


def test_only_a_conflict_that_the_judge_has_can_be_accepted() -> None:
    """A conflict that nobody recorded is not accepted for the judge's seat."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        response = client.post(
            "/api/v1/debates/1/judges/1/accepted-conflicts",
            json={
                "conflicts": [
                    {
                        "type": "with_speaker",
                        "speaker_id": 3,
                        "level": "never",
                        "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/conflicts-not-found"
    assert response.json()["judge_ids"] == [1]


def test_conflict_is_accepted_for_a_seat_that_exists() -> None:
    """A judge who is not on the debate has no seat to accept anything for."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        response = client.post(
            "/api/v1/debates/1/judges/1/accepted-conflicts",
            json={
                "conflicts": [
                    {
                        "type": "with_speaker",
                        "speaker_id": 3,
                        "level": "never",
                        "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_judge_on_a_debate_cannot_be_deleted() -> None:
    """A panel does not lose a judge because somebody tidied the list of judges."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        seat = {"type": "seat", "debate_id": 1, "role": "chair"}
        refused = client.delete("/api/v1/judges/1")
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {"judge_id": 1, "origin": seat, "destination": {"type": "unplaced"}}
                ],
            },
        ).raise_for_status()
        deleted = client.delete("/api/v1/judges/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/judge-on-debate"
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT


def test_draw_with_judges_on_it_is_not_deleted() -> None:
    """Deleting a draw from an out-of-date page does not take the judges off."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=None)
        _put_on_debate(client, judge_id=1, debate_id=1, role="chair").raise_for_status()
        seat = {"type": "seat", "debate_id": 1, "role": "chair"}
        refused = client.delete("/api/v1/rounds/1/draw")
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {"judge_id": 1, "origin": seat, "destination": {"type": "unplaced"}}
                ],
            },
        ).raise_for_status()
        deleted = client.delete("/api/v1/rounds/1/draw")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/round-has-judges"
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT


def test_tournament_with_judges_on_debates_can_be_deleted() -> None:
    """A panel, and the conflicts accepted for it, do not stop the deletion."""
    with http_client() as client:
        _draw_one_debate(client)
        _add_judge(client, "Emmeline Pankhurst", institution_id=1)
        _put_on_debate_with_conflicts(client).raise_for_status()
        response = client.delete("/api/v1/tournaments/1")

    assert response.status_code == http.HTTPStatus.NO_CONTENT


def test_round_without_a_draw_has_no_judge_places() -> None:
    """There are no debates to put judges on until the round is drawn."""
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
        listed = client.get("/api/v1/rounds/1/draw/judges")
        moved = _put_on_debate(client, judge_id=1, debate_id=1, role="chair")

    assert listed.status_code == http.HTTPStatus.NOT_FOUND
    assert moved.status_code == http.HTTPStatus.NOT_FOUND
