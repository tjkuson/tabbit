import http
from collections.abc import Mapping

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient) -> None:
    """Add Manchester with speakers 1 to 3, and Zagreb with speakers 4 to 6."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Australs",
            "slug": "australs",
            "regulations": {"format": "australs"},
        },
    )
    for team_id, team in ((1, "Manchester"), (2, "Zagreb")):
        client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        for speaker in ("Ada", "Alan", "Emmeline"):
            client.post(
                "/api/v1/speakers",
                json={"name": speaker, "team_id": team_id, "institution_id": None},
            )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})


def _add_judge(client: TestClient, name: str, *, role: str) -> None:
    """Add a judge, and put them on debate 1."""
    judge = client.post(
        "/api/v1/judges",
        json={
            "name": name,
            "tournament_id": 1,
            "institution_id": None,
            "highest_role": "chair",
            "base_score": 8,
        },
    ).json()
    client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": judge["id"],
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": role},
                },
            ],
        },
    ).raise_for_status()


def _draw_round(client: TestClient) -> dict[str, int]:
    """Draw a preliminary debate that has no judges yet, and give its sides."""
    _add_teams(client)
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    [debate] = client.post("/api/v1/rounds/1/draw").json()
    return dict(debate["team_ids"])


def _draw_final(client: TestClient) -> None:
    """Draw a final where Zagreb is the first seed, with judge 1 in the chair."""
    _add_teams(client)
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 2,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break", json={"team_ids": [2, 1], "ties": [[2, 1]]}
    )
    client.post(
        "/api/v1/rounds",
        json={
            "name": "Final",
            "sequence": 1,
            "tournament_id": 1,
            "kind": "elimination",
        },
    )
    client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
    client.post("/api/v1/rounds/1/draw").raise_for_status()
    _add_judge(client, "Dorothy", role="chair")


def _decision(
    sides: Mapping[str, int],
    votes: Mapping[int, str],
    *,
    revision: int = 1,
) -> dict[str, object]:
    """Have each judge give the side that they vote for four more marks a speech.

    The debate changed once, when it got a chair.
    """
    speakers = {
        1: {"substantive": [1, 2, 3], "reply": 1},
        2: {"substantive": [4, 5, 6], "reply": 5},
    }
    won = {"substantive": [78, 76, 77], "reply": 38.5}
    lost = {"substantive": [74, 72, 73], "reply": 36.5}
    return {
        "type": "australs_panel_decision",
        "revision": revision,
        "speakers": {side: speakers[team_id] for side, team_id in sides.items()},
        "ballots": [
            {
                "judge_id": judge_id,
                "vote": vote,
                "marks": {side: won if side == vote else lost for side in sides},
            }
            for judge_id, vote in votes.items()
        ],
    }


def _save(client: TestClient, decision: Mapping[str, object]) -> httpx2.Response:
    return client.put("/api/v1/debates/1/result", json=decision)


def test_panels_decision_is_saved() -> None:
    """It comes back as it was given, with a revision."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        decision = _decision(sides, {1: "negative"})
        response = _save(client, decision)
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == decision | {"revision": 2}


def test_each_mark_is_for_whoever_gave_the_speech() -> None:
    with http_client() as client:
        _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        sides = client.get("/api/v1/debates/1").json()["team_ids"]
        [manchester] = [side for side, team_id in sides.items() if team_id == 1]
        _save(client, _decision(sides, {1: manchester})).raise_for_status()
        speakers = client.get("/api/v1/tournaments/1/speaker-standings").json()
        replies = client.get("/api/v1/tournaments/1/reply-standings").json()

    assert {entry["speaker_id"]: entry["total"] for entry in speakers} == {
        1: 78,
        2: 76,
        3: 77,
        4: 74,
        5: 72,
        6: 73,
    }
    assert {entry["speaker_id"]: entry["total"] for entry in replies} == {
        1: 38.5,
        5: 36.5,
    }


def test_speaker_who_has_spoken_cannot_be_deleted() -> None:
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _save(client, _decision(sides, {1: "negative"})).raise_for_status()
        response = client.delete("/api/v1/speakers/3")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/speaker-has-spoken"


def test_chair_decides_a_debate_with_level_votes() -> None:
    """Only the judges who agreed with the chair count for the scores."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _add_judge(client, "Marie", role="panellist")
        votes = {1: "negative", 2: "affirmative"}
        _save(client, _decision(sides, votes)).raise_for_status()
        debate = client.get("/api/v1/debates/1").json()

    assert debate["team_results"] == [
        {
            "type": "australs",
            "team_id": sides["affirmative"],
            "has_won": False,
            "votes": 1,
            "score": 255.5,
        },
        {
            "type": "australs",
            "team_id": sides["negative"],
            "has_won": True,
            "votes": 1,
            "score": 269.5,
        },
    ]


def test_level_votes_need_a_chair() -> None:
    """Neither panellist has a vote that counts for more."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="panellist")
        _add_judge(client, "Marie", role="panellist")
        decision = _decision(sides, {1: "negative", 2: "affirmative"}, revision=0)
        response = _save(client, decision)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/votes-level"


def _swap_chair(client: TestClient) -> httpx2.Response:
    """Have judge 2 take the chair from judge 1."""
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
    return client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {"judge_id": 1, "origin": chair, "destination": panellist},
                {"judge_id": 2, "origin": panellist, "destination": chair},
            ],
        },
    )


def test_chair_who_settled_level_votes_stays_in_the_chair() -> None:
    """The other judge voted for the other team, so it would win instead."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _add_judge(client, "Marie", role="panellist")
        votes = {1: "negative", 2: "affirmative"}
        _save(client, _decision(sides, votes)).raise_for_status()
        response = _swap_chair(client)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-have-ballots"
    assert response.json()["judge_ids"] == [1]


def test_ballots_are_out_of_date_once_somebody_else_is_in_the_chair() -> None:
    """The votes are level, so another team would win than when they were typed."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _add_judge(client, "Marie", role="panellist")
        decision = _decision(sides, {1: "negative", 2: "affirmative"})
        _swap_chair(client).raise_for_status()
        response = _save(client, decision)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"


def test_chair_can_change_if_the_panel_agreed() -> None:
    """Sending the saved result back still changes nothing."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _add_judge(client, "Marie", role="panellist")
        votes = {1: "negative", 2: "negative"}
        saved = _save(client, _decision(sides, votes)).json()
        _swap_chair(client).raise_for_status()
        sent_back = _save(client, saved)

    assert sent_back.json() == saved | {"revision": 3}


def test_every_judge_with_a_vote_gives_a_ballot() -> None:
    """One who did not come has to be taken off the debate."""
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        _add_judge(client, "Marie", role="panellist")
        response = _save(client, _decision(sides, {1: "negative"}))

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-without-ballot"
    assert response.json()["judge_ids"] == [2]


def test_marks_have_to_be_on_the_scale_of_the_tournament() -> None:
    """The affirmative got 74, 72, and 73 for its main speeches."""
    scale = {"lowest": 75, "highest": 80, "step": "whole_marks"}
    with http_client() as client:
        sides = _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        client.patch(
            "/api/v1/tournaments/1",
            json={"regulations": {"format": "australs", "substantive_marks": scale}},
        ).raise_for_status()
        response = _save(client, _decision(sides, {1: "negative"}))

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/marks-not-allowed"
    assert response.json()["marks"] == [
        {
            "judge_id": 1,
            "side": "affirmative",
            "speech": speech,
            "mark": mark,
            "allowed": scale,
        }
        for speech, mark in (("first", 74), ("second", 72), ("third", 73))
    ]


def test_final_needs_three_speakers_on_each_team() -> None:
    """Two are enough until then. The chair cannot give a ballot before the toss."""
    sides = {"affirmative": 1, "negative": 2}
    iron_person = {
        "speakers": {
            "affirmative": {
                "substantive": [1, 2, 2],
                "reply": 1,
                "iron_person_permission": "given",
            },
            "negative": {"substantive": [4, 5, 6], "reply": 4},
        },
    }
    with http_client() as client:
        _draw_final(client)
        drawn = client.get("/api/v1/debates/1").json()
        before_toss = _save(client, _decision(sides, {1: "affirmative"}))
        client.put(
            "/api/v1/debates/1/toss",
            json={"first_team_id": 1, "revision": 1},
        ).raise_for_status()
        decision = _decision(sides, {1: "affirmative"}, revision=2)
        two_speakers = _save(client, decision | iron_person)
        three_speakers = _save(client, decision)
        final = client.get("/api/v1/debates/1").json()

    assert drawn["result_types"] == ["ruling"]
    assert before_toss.status_code == http.HTTPStatus.CONFLICT
    assert before_toss.json()["type"] == "/problems/sides-not-set"
    assert two_speakers.status_code == http.HTTPStatus.CONFLICT
    assert two_speakers.json()["type"] == "/problems/iron-person-team"
    assert two_speakers.json()["team_ids"] == [1]
    assert three_speakers.status_code == http.HTTPStatus.CREATED
    assert final["result_types"] == ["australs_panel_decision", "ruling"]
    assert final["team_results"][0]["has_won"] is True


@pytest.mark.parametrize(
    ("change", "location"),
    [
        pytest.param(
            {"speakers": {"affirmative": {"substantive": [1, 2, 3], "reply": 1}}},
            ["speakers"],
            id="side without speakers",
        ),
        pytest.param(
            {
                "speakers": {
                    "affirmative": {"substantive": [1, 2, 3], "reply": 3},
                    "negative": {"substantive": [4, 5, 6], "reply": 4},
                },
            },
            ["speakers", "affirmative"],
            id="reply by the third speaker",
        ),
        pytest.param(
            {
                "speakers": {
                    "affirmative": {"substantive": [1, 2, 2], "reply": 1},
                    "negative": {"substantive": [4, 5, 6], "reply": 4},
                },
            },
            ["speakers", "affirmative"],
            id="iron-person team without a word on its permission",
        ),
        pytest.param(
            {
                "ballots": [
                    {
                        "judge_id": 1,
                        "vote": "affirmative",
                        "marks": {
                            side: {"substantive": [75, 75, 75], "reply": 37.5}
                            for side in ("affirmative", "negative")
                        },
                    },
                ],
            },
            ["ballots", 0],
            id="ballot with equal totals",
        ),
        pytest.param(
            {
                "ballots": [
                    {
                        "judge_id": 1,
                        "vote": "affirmative",
                        "marks": {
                            "affirmative": {"substantive": [76, 76, 76], "reply": 38},
                            "negative": {"substantive": [75, 75, 75], "reply": 37.5},
                        },
                    },
                ]
                * 2,
            },
            ["ballots"],
            id="two ballots from one judge",
        ),
        pytest.param(
            {
                "ballots": [
                    {
                        "judge_id": 1,
                        "vote": "negative",
                        "marks": {
                            "affirmative": {"substantive": [76, 76, 76], "reply": 38},
                            "negative": {"substantive": [75, 75, 75], "reply": 37.5},
                        },
                    },
                ],
            },
            ["ballots", 0],
            id="ballot with a vote for the lower total",
        ),
    ],
)
def test_error_says_which_part_of_a_result_is_not_allowed(
    change: dict[str, object],
    location: list[str | int],
) -> None:
    """Whoever sent it can then find what to correct."""
    decision = _decision({"affirmative": 1, "negative": 2}, {1: "negative"})
    with http_client() as client:
        _draw_round(client)
        _add_judge(client, "Dorothy", role="chair")
        response = _save(client, decision | change)

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "australs_panel_decision", *location]
