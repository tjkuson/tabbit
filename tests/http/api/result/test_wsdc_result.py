import http
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient) -> None:
    """Add Manchester with speakers 1 to 3, and Zagreb with speakers 4 to 6."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Schools",
            "slug": "schools",
            "regulations": {"format": "wsdc"},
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


def _draw_with_panel(client: TestClient) -> dict[str, int]:
    """Draw a preliminary debate, and say which team has which side.

    Judge 1 is its chair, judges 2 and 3 are panellists, and judge 4 is a trainee.
    """
    _add_teams(client)
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    [debate] = client.post("/api/v1/tournaments/1/preliminary-draw").json()
    _add_judge(client, "Dorothy", role="chair")
    _add_judge(client, "Marie", role="panellist")
    _add_judge(client, "Niels", role="panellist")
    _add_judge(client, "Rosalind", role="trainee")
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


def _move_panellist(
    client: TestClient,
    judge_id: int,
    destination: dict[str, object],
) -> httpx2.Response:
    """Ask to give a panellist on the debate another place."""
    seat = {"type": "seat", "debate_id": 1, "role": "panellist"}
    return client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": judge_id,
                    "origin": seat,
                    "destination": destination,
                },
            ],
        },
    )


def _marks(style: float) -> dict[str, object]:
    """Give a team the same style in every speech, with a reply worth half as much."""
    speech = {
        "style": style,
        "content": 28,
        "strategy": 14,
        "points_of_information": 0.5,
    }
    return {
        "substantive": [speech, speech, speech],
        "reply": {"style": style / 2, "content": 14, "strategy": 7},
    }


def _decision(
    sides: dict[str, int],
    *judge_ids: int,
    absent: Sequence[int] = (),
    manchester: Sequence[int] = (1, 2, 3),
    proposition_style: float = 29,
    opposition_style: float = 27,
    vote: str = "proposition",
) -> dict[str, object]:
    """Fill in the same ballot for each judge. `manchester` gives its main speeches."""
    speakers = {
        1: {"announced": [1, 2, 3], "substantive": [*manchester], "reply": 1},
        2: {"announced": [4, 5, 6], "substantive": [4, 5, 6], "reply": 4},
    }
    marks = {
        "proposition": _marks(proposition_style),
        "opposition": _marks(opposition_style),
    }
    return {
        "type": "wsdc_panel_decision",
        "revision": 0,
        "senior_judge_id": None,
        "speakers": {
            "proposition": speakers[sides["proposition"]],
            "opposition": speakers[sides["opposition"]],
        },
        "ballots": [
            {"judge_id": judge_id, "vote": vote, "marks": marks}
            for judge_id in judge_ids
        ],
        "absent_judge_ids": [*absent],
    }


def test_panels_decision_is_saved() -> None:
    """It comes back as it was given, with a revision."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        decision = _decision(sides, 1, 2, absent=[3]) | {"senior_judge_id": 1}
        response = client.put("/api/v1/debates/1/result", json=decision)
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == decision | {"revision": 1}


def test_result_goes_with_the_teams_when_their_sides_are_put_right() -> None:
    """They debated on each other's sides, and the ballots are for what they said."""
    with http_client() as client:
        drawn = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(drawn, 1, 2, 3, proposition_style=29, opposition_style=27),
        ).raise_for_status()
        debated = {
            "proposition": drawn["opposition"],
            "opposition": drawn["proposition"],
        }
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={"debates": [{"debate_id": 1, "revision": 1, "team_ids": debated}]},
        ).raise_for_status()
        result = client.get("/api/v1/debates/1/result").json()

    corrected = _decision(
        debated, 1, 2, 3, proposition_style=27, opposition_style=29, vote="opposition"
    )
    assert result == corrected | {"revision": 2}


@pytest.mark.parametrize(
    ("result", "location"),
    [
        pytest.param(
            _decision({"proposition": 1, "opposition": 2}, 1, opposition_style=29),
            ["wsdc_panel_decision", "ballots", 0],
            id="ballot with equal totals",
        ),
        pytest.param(
            _decision({"proposition": 1, "opposition": 2}, 1, vote="opposition"),
            ["wsdc_panel_decision", "ballots", 0],
            id="ballot with a vote for the lower total",
        ),
        pytest.param(
            _decision({"proposition": 1, "opposition": 2}, 1, 2, 2),
            ["wsdc_panel_decision", "ballots"],
            id="two ballots from one judge",
        ),
        pytest.param(
            _decision({"proposition": 1, "opposition": 2}, 1, absent=[2, 2]),
            ["wsdc_panel_decision", "absent_judge_ids"],
            id="judge absent twice",
        ),
        pytest.param(
            _decision({"proposition": 1, "opposition": 2}, 1, 2, absent=[2]),
            ["wsdc_panel_decision"],
            id="judge who gave a ballot was absent",
        ),
        pytest.param(
            {"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [1, 1]},
            ["wsdc_walkover", "absent_team_ids"],
            id="team absent twice",
        ),
    ],
)
def test_error_says_which_part_of_a_result_is_not_allowed(
    result: dict[str, object],
    location: list[str | int],
) -> None:
    """Whoever sent it can then find what to correct."""
    with http_client() as client:
        _draw_with_panel(client)
        response = client.put("/api/v1/debates/1/result", json=result)

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", *location]


@pytest.mark.parametrize(
    ("judge_ids", "absent"),
    [
        pytest.param([1, 2, 3, 4], [], id="gave a ballot"),
        pytest.param([1, 2, 3], [4], id="absent"),
    ],
)
def test_trainee_has_no_ballot_to_give(judge_ids: list[int], absent: list[int]) -> None:
    """The panel would count as one of five."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        response = client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, *judge_ids, absent=absent),
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-without-vote"
    assert response.json()["judge_ids"] == [4]


def test_judge_with_a_vote_has_to_give_a_ballot_or_be_absent() -> None:
    """Whoever counted the ballots did not know that judge 3 was on the panel."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        response = client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2),
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-without-ballot"
    assert response.json()["judge_ids"] == [3]


def test_result_still_says_who_was_absent_after_they_leave_the_debate() -> None:
    with http_client() as client:
        sides = _draw_with_panel(client)
        decision = _decision(sides, 1, 2, absent=[3])
        client.put("/api/v1/debates/1/result", json=decision).raise_for_status()
        _move_panellist(client, 3, {"type": "unplaced"}).raise_for_status()
        result = client.get("/api/v1/debates/1/result").json()

    assert result == decision | {"revision": 1}


def test_result_can_be_corrected_after_an_absent_judge_leaves_the_debate() -> None:
    """Judge 3 was still absent when the marks turn out to be wrong."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        _move_panellist(client, 3, {"type": "unplaced"}).raise_for_status()
        correction = _decision(sides, 1, 2, absent=[3], proposition_style=30)
        response = client.put(
            "/api/v1/debates/1/result",
            json=correction | {"revision": 1},
        )

    assert response.status_code == http.HTTPStatus.OK


def test_nobody_gets_a_vote_in_a_debate_that_ballots_have_decided() -> None:
    """The trainee had judged it in judge 3's place, so every ballot is entered again.

    By rule 11.9(a), nobody is then missing from the panel.
    """
    trainee = {"type": "seat", "debate_id": 1, "role": "trainee"}
    panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
    promotion = {
        "moves": [{"judge_id": 4, "origin": trainee, "destination": panellist}],
    }
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        _move_panellist(client, 3, {"type": "unplaced"}).raise_for_status()
        refused = client.patch("/api/v1/rounds/1/draw/judges", json=promotion)
        client.delete(
            "/api/v1/debates/1/result",
            params={"revision": 1},
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json=promotion,
        ).raise_for_status()
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, 4) | {"revision": 2},
        ).raise_for_status()
        debate = client.get("/api/v1/debates/1").json()

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/ballots-entered"
    assert refused.json()["debate_ids"] == [1]
    assert [result["votes"] for result in debate["team_results"]] == [3, 0]


def test_absent_judge_can_be_put_back_on_the_debate() -> None:
    """They were taken off it by mistake, and the result already accounts for them."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        _move_panellist(client, 3, {"type": "unplaced"}).raise_for_status()
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 3,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "panellist",
                        },
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.OK


def test_judge_whom_a_result_says_was_absent_cannot_be_deleted() -> None:
    """The panel would seem to have been smaller."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        _move_panellist(client, 3, {"type": "unplaced"}).raise_for_status()
        response = client.delete("/api/v1/judges/3")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judge-on-debate"


def test_debate_says_how_each_team_did() -> None:
    """Judge 3 was missing, so rule 11.9(c) gives the winner a third ballot."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        debate = client.get("/api/v1/debates/1").json()

    assert debate["status"] == "held"
    assert debate["team_results"] == [
        {
            "type": "wsdc_judged",
            "team_id": sides["proposition"],
            "has_won": True,
            "ballots": 3,
            "votes": 2,
            "score": 250,
        },
        {
            "type": "wsdc_judged",
            "team_id": sides["opposition"],
            "has_won": False,
            "ballots": 0,
            "votes": 0,
            "score": 243,
        },
    ]


@pytest.mark.parametrize(
    ("url", "body"),
    [
        pytest.param(
            "/api/v1/debates/1/toss",
            {"first_team_id": 1, "revision": 0},
            id="toss",
        ),
        pytest.param(
            "/api/v1/debates/1/result",
            {"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [1]},
            id="result",
        ),
    ],
)
def test_debate_is_not_changed_by_somebody_who_saw_an_older_revision(
    url: str,
    body: dict[str, object],
) -> None:
    """Somebody else has entered the toss since."""
    with http_client() as client:
        _draw_final(client)
        client.put(
            "/api/v1/debates/1/toss",
            json={"first_team_id": 2, "revision": 0},
        ).raise_for_status()
        before = client.get("/api/v1/debates/1").json()
        response = client.put(url, json=body)
        after = client.get("/api/v1/debates/1").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"
    assert after == before


def test_toss_that_is_sent_again_is_recorded_once() -> None:
    """Whoever sent it may not have seen that it arrived the first time."""
    url = "/api/v1/debates/1/toss"
    toss = {"first_team_id": 1, "revision": 0}
    with http_client() as client:
        _draw_final(client)
        client.put(url, json=toss).raise_for_status()
        again = client.put(url, json=toss)
        debate = client.get("/api/v1/debates/1").json()

    assert again.status_code == http.HTTPStatus.OK
    assert debate["revision"] == 1


def test_debate_that_does_not_exist_has_no_toss() -> None:
    with http_client() as client:
        response = client.put(
            "/api/v1/debates/1/toss",
            json={"first_team_id": 1, "revision": 0},
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_judge_who_gave_a_ballot_keeps_their_vote() -> None:
    """Judge 3 fell ill and gave no ballot, so only they can be taken off."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        taken_off = _move_panellist(client, 2, {"type": "unplaced"})
        demoted = _move_panellist(
            client,
            2,
            {"type": "seat", "debate_id": 1, "role": "trainee"},
        )
        without_ballot = _move_panellist(client, 3, {"type": "unplaced"})

    assert taken_off.status_code == http.HTTPStatus.CONFLICT
    assert taken_off.json()["type"] == "/problems/judges-have-ballots"
    assert taken_off.json()["judge_ids"] == [2]
    assert demoted.status_code == http.HTTPStatus.CONFLICT
    assert without_ballot.status_code == http.HTTPStatus.OK


def test_panels_decision_can_be_corrected_to_a_walkover() -> None:
    """The ballots were for another debate, and this one was never held."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, 3),
        ).raise_for_status()
        response = client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 1, "absent_team_ids": [2]},
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.OK
    assert saved == {"type": "wsdc_walkover", "revision": 2, "absent_team_ids": [2]}


def test_announced_speaker_cannot_be_deleted() -> None:
    """Speaker 3 was announced, although speaker 1 spoke in their place."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, 3, manchester=[1, 2, 1]),
        ).raise_for_status()
        response = client.delete("/api/v1/speakers/3")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/speaker-has-spoken"


def test_teams_toss_for_their_sides_before_a_final() -> None:
    """The draw has only their places in the bracket."""
    with http_client() as client:
        _draw_final(client)
        drawn = client.get("/api/v1/debates/1").json()
        response = client.put(
            "/api/v1/debates/1/toss", json={"first_team_id": 1, "revision": 0}
        )
        tossed = client.get("/api/v1/debates/1").json()

    assert response.status_code == http.HTTPStatus.OK
    assert drawn["team_ids"] == {"higher_place": 2, "lower_place": 1}
    assert drawn["result_types"] == ["wsdc_walkover", "ruling"]
    assert tossed["team_ids"] == {"proposition": 1, "opposition": 2}


def test_marks_stay_with_the_teams_when_the_toss_is_corrected() -> None:
    """Manchester had the better style, whichever side it was on."""
    with http_client() as client:
        _draw_final(client)
        client.put("/api/v1/debates/1/toss", json={"first_team_id": 1, "revision": 0})
        decision = _decision(
            {"proposition": 1, "opposition": 2},
            1,
            proposition_style=29,
            opposition_style=27,
        )
        client.put(
            "/api/v1/debates/1/result",
            json=decision | {"revision": 1},
        ).raise_for_status()
        client.put("/api/v1/debates/1/toss", json={"first_team_id": 2, "revision": 2})
        result = client.get("/api/v1/debates/1/result").json()

    corrected = _decision(
        {"proposition": 2, "opposition": 1},
        1,
        proposition_style=27,
        opposition_style=29,
        vote="opposition",
    )
    assert result == corrected | {"revision": 3}


def test_ballots_have_to_wait_for_the_toss() -> None:
    """Nobody can say which side a judge marked until then."""
    with http_client() as client:
        _draw_final(client)
        response = client.put(
            "/api/v1/debates/1/result",
            json=_decision({"proposition": 1, "opposition": 2}, 1),
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/sides-not-set"


def test_sides_of_a_preliminary_debate_come_from_the_draw() -> None:
    """The draw keeps them even, so no toss decides them."""
    with http_client() as client:
        _draw_with_panel(client)
        response = client.put(
            "/api/v1/debates/1/toss", json={"first_team_id": 1, "revision": 0}
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/sides-drawn"


@pytest.mark.parametrize(
    ("url", "body"),
    [
        pytest.param(
            "/api/v1/debates/1/toss", {"first_team_id": 3, "revision": 0}, id="toss"
        ),
        pytest.param(
            "/api/v1/debates/1/result",
            {"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [3]},
            id="walkover",
        ),
    ],
)
def test_team_has_to_be_in_the_debate(url: str, body: dict[str, object]) -> None:
    """There is no team 3 in the final."""
    with http_client() as client:
        _draw_final(client)
        response = client.put(url, json=body)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/teams-not-in-debate"


def test_one_team_has_to_win_a_final() -> None:
    """Both teams can only be absent, and lose, in a preliminary debate."""
    with http_client() as client:
        _draw_final(client)
        response = client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [1, 2]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-without-winner"


def test_no_feedback_is_owed_on_a_judge_who_gave_no_ballot() -> None:
    """Judge 3 was on the panel, but did not decide the debate."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert missing == [
        {"type": "team", "debate_id": 1, "team_id": 1},
        {"type": "team", "debate_id": 1, "team_id": 2},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 2},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 4},
        {"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 1},
    ]


def test_feedback_on_a_judge_who_gave_no_ballot_is_not_taken() -> None:
    """Judge 3 left before the end, after the chair had given feedback on them."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "judge", "judge_id": 1},
                "judge_id": 3,
                "score": 8,
            },
        ).raise_for_status()
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        kept = client.get("/api/v1/feedback/1").json()
        from_team = client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 1},
                "judge_id": 3,
                "score": 8,
            },
        )

    assert kept["is_taken"] is False
    assert from_team.status_code == http.HTTPStatus.CONFLICT
    assert from_team.json()["type"] == "/problems/feedback-not-taken"


def test_absent_judge_did_not_judge_if_they_become_a_trainee() -> None:
    """The tournament takes feedback on trainees, but this one was not there."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, absent=[3]),
        ).raise_for_status()
        _move_panellist(
            client,
            3,
            {"type": "seat", "debate_id": 1, "role": "trainee"},
        ).raise_for_status()
        response = client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "judge", "judge_id": 1},
                "judge_id": 3,
                "score": 8,
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/feedback-not-taken"


def test_debate_with_feedback_does_not_become_a_walkover() -> None:
    """The feedback has to be deleted first, or it would count for a judge's score."""
    with http_client() as client:
        sides = _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json=_decision(sides, 1, 2, 3),
        ).raise_for_status()
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 1},
                "judge_id": 2,
                "score": 8,
            },
        ).raise_for_status()
        response = client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 1, "absent_team_ids": [1]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-has-feedback"


def test_no_feedback_is_taken_from_a_debate_that_was_not_held() -> None:
    """Team 1 was absent, so nobody was judged."""
    with http_client() as client:
        _draw_with_panel(client)
        client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [1]},
        ).raise_for_status()
        response = client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 2},
                "judge_id": 1,
                "score": 6,
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/feedback-not-taken"
