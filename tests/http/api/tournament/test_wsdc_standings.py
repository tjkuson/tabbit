import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _hold_debate(client: TestClient, *, absent_judges: int = 0) -> None:
    """Hold a debate that Manchester wins, on the ballot of the only judge to come.

    Speaker 1 gives all three of its main speeches, and speaker 2 its reply. The other
    team is a swing team.
    """
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester Schools", "slug": "schools", "format": "wsdc"},
    )
    for team_id, team, kind in ((1, "Manchester", "competing"), (2, "Zagreb", "swing")):
        client.post(
            "/api/v1/teams",
            json={"name": team, "tournament_id": 1, "kind": kind},
        )
        for speaker in ("Ada", "Alan", "Emmeline"):
            client.post(
                "/api/v1/speakers",
                json={"name": speaker, "team_id": team_id, "institution_id": None},
            )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    [debate] = client.post("/api/v1/tournaments/1/preliminary-draw").json()
    absent_ids = list(range(2, 2 + absent_judges))
    for judge_id in (1, *absent_ids):
        role = "chair" if judge_id == 1 else "panellist"
        client.post(
            "/api/v1/judges",
            json={
                "name": "Dorothy",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": judge_id,
                        "origin": {"type": "unplaced"},
                        "destination": {"type": "seat", "debate_id": 1, "role": role},
                    },
                ],
            },
        ).raise_for_status()

    speakers = {
        1: {"announced": [1, 2, 3], "substantive": [1, 1, 1], "reply": 2},
        2: {"announced": [4, 5, 6], "substantive": [4, 5, 6], "reply": 4},
    }
    marks = {
        1: {
            "substantive": [{"style": 31, "content": 28, "strategy": 14}] * 3,
            "reply": {"style": 15.5, "content": 14, "strategy": 7},
        },
        2: {
            "substantive": [{"style": 28, "content": 28, "strategy": 14}] * 3,
            "reply": {"style": 14, "content": 14, "strategy": 7},
        },
    }
    proposition = debate["team_ids"]["proposition"]
    opposition = debate["team_ids"]["opposition"]
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "wsdc_panel_decision",
            "revision": 0,
            "speakers": {
                "proposition": speakers[proposition],
                "opposition": speakers[opposition],
            },
            "ballots": [
                {
                    "judge_id": 1,
                    "marks": {
                        "proposition": marks[proposition],
                        "opposition": marks[opposition],
                    },
                },
            ],
            "absent_judge_ids": absent_ids,
        },
    ).raise_for_status()


def test_teams_are_ranked_by_what_the_judges_gave_them() -> None:
    """The panel was short of two judges, who count for the winner."""
    with http_client() as client:
        _hold_debate(client)
        standings = client.get("/api/v1/tournaments/1/team-standings").json()

    assert standings == [
        {
            "type": "wsdc",
            "rank": 1,
            "team_id": 1,
            "wins": 1,
            "pending_forfeits": 0,
            "ballots": 3,
            "average_score": 255.5,
        },
        {
            "type": "wsdc",
            "rank": 2,
            "team_id": 2,
            "wins": 0,
            "pending_forfeits": 0,
            "ballots": 0,
            "average_score": 245,
        },
    ]


def test_speakers_are_ranked_by_the_speeches_that_were_their_own() -> None:
    """Substitute speeches do not count, and nobody on a swing team is ranked."""
    with http_client() as client:
        _hold_debate(client)
        standings = client.get("/api/v1/tournaments/1/speaker-standings").json()

    assert standings == [
        {
            "type": "wsdc",
            "rank": 1,
            "speaker_id": 1,
            "average_score": 73,
            "speeches": [{"round_id": 1, "debate_id": 1, "score": 73}],
        },
    ]


def test_replies_are_ranked_apart_from_other_speeches() -> None:
    """A reply is marked out of half as much."""
    with http_client() as client:
        _hold_debate(client)
        standings = client.get("/api/v1/tournaments/1/reply-standings").json()

    assert standings == [
        {
            "type": "wsdc",
            "rank": 1,
            "speaker_id": 2,
            "average_score": 36.5,
            "speeches": [{"round_id": 1, "debate_id": 1, "score": 36.5}],
        },
    ]


def test_team_with_two_substitute_speeches_cannot_break() -> None:
    """By rule 7.1(c), one is allowed over all the preliminary rounds."""
    with http_client() as client:
        _hold_debate(client)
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
        [team] = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert team["standing"]["team_id"] == 1
    assert team["type"] == "too_many_substitutes"


def test_tournament_chooses_how_ballots_are_counted() -> None:
    """Four of five judges were absent, so the win is worth five ballots or three."""
    with http_client() as client:
        _hold_debate(client, absent_judges=4)
        [by_the_rules, _] = client.get("/api/v1/tournaments/1/team-standings").json()
        client.patch(
            "/api/v1/tournaments/1",
            json={"ballot_count": "out_of_three"},
        ).raise_for_status()
        [out_of_three, _] = client.get("/api/v1/tournaments/1/team-standings").json()

    assert by_the_rules["ballots"] == 5
    assert out_of_three["ballots"] == 3


def test_british_parliamentary_has_no_reply_standings() -> None:
    """The error blames the format, as the tournament is there."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "format": "british_parliamentary",
            },
        )
        response = client.get("/api/v1/tournaments/1/reply-standings")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert "This tournament's format does not have" in response.json()["detail"]
