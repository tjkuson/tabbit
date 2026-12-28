import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, rounds: int) -> None:
    """Add four teams and two rooms to a tournament that draws round by round."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Schools",
            "slug": "schools",
            "regulations": {"format": "wsdc", "draw_method": "round_by_round"},
        },
    )
    for team in ("Manchester", "Imperial", "Oxford", "Zagreb"):
        client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
    for room in ("Room 3.204", "Room 4.209"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    for sequence in range(1, rounds + 1):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )


def _add_break_category(client: TestClient) -> None:
    """Add a category where the best two teams break."""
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


def test_team_that_withdrew_is_not_drawn() -> None:
    """The two teams that are left meet each other."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        response = client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        client.put("/api/v1/teams/2/withdrawal", json={"round_id": 1})
        team = client.get("/api/v1/teams/1").json()
        teams = client.get("/api/v1/rounds/1/availability").json()["teams"]
        [debate] = client.post("/api/v1/rounds/1/draw").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert response.json() == {"round_id": 1}
    assert team["withdrawal"] == {"round_id": 1}
    assert {team["team_id"] for team in teams if team["has_withdrawn"]} == {1, 2}
    assert set(debate["team_ids"].values()) == {3, 4}


def test_team_can_withdraw_before_another_round_instead() -> None:
    """The round that a team first misses can be corrected."""
    with http_client() as client:
        _add_teams(client, rounds=2)
        client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        corrected = client.put("/api/v1/teams/1/withdrawal", json={"round_id": 2})
        team = client.get("/api/v1/teams/1").json()

    assert corrected.status_code == http.HTTPStatus.OK
    assert corrected.json() == {"round_id": 2}
    assert team["withdrawal"] == {"round_id": 2}


def test_team_that_withdrew_cannot_break() -> None:
    """It is listed with the reason, as it is eligible for the category."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        _add_break_category(client)
        client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    prospects = {entry["standing"]["team_id"]: entry["type"] for entry in eligible}
    assert prospects == {
        1: "withdrew",
        2: "contender",
        3: "contender",
        4: "contender",
    }


def test_debate_is_forfeited_by_a_team_that_withdrew() -> None:
    """By rule 6.4(e), the other team wins by three ballots."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        [debate, _] = client.post("/api/v1/rounds/1/draw").json()
        team_ids = debate["team_ids"]
        client.put(
            f"/api/v1/teams/{team_ids['proposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        forfeited = client.get("/api/v1/debates/1").json()

    assert debate["result_types"] == ["wsdc_panel_decision", "wsdc_walkover", "ruling"]
    assert forfeited["status"] == "forfeited"
    assert forfeited["result_types"] == []
    assert forfeited["team_results"] == [
        {
            "type": "wsdc_walkover",
            "team_id": team_ids["proposition"],
            "has_won": False,
            "ballots": 0,
        },
        {
            "type": "wsdc_walkover",
            "team_id": team_ids["opposition"],
            "has_won": True,
            "ballots": 3,
        },
    ]


def test_forfeit_waits_for_other_debates_if_every_round_is_drawn_in_advance() -> None:
    """By rule 6.4(d), those of the team that stayed decide what it is given."""
    with http_client() as client:
        _add_teams(client, rounds=2)
        client.patch(
            "/api/v1/tournaments/1",
            json={"regulations": {"format": "wsdc", "draw_method": "in_advance"}},
        ).raise_for_status()
        debate, *_ = client.post("/api/v1/tournaments/1/preliminary-draw").json()
        left_id = debate["team_ids"]["proposition"]
        stayed_id = debate["team_ids"]["opposition"]
        client.put(
            f"/api/v1/teams/{left_id}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        forfeited = client.get("/api/v1/debates/1").json()
        standings = client.get("/api/v1/tournaments/1/team-standings").json()

    [_, unopposed] = forfeited["team_results"]
    [of_team] = [entry for entry in standings if entry["team_id"] == stayed_id]
    assert unopposed == {"type": "wsdc_unopposed", "team_id": stayed_id}
    assert of_team["scores"][0] == {"measure": "wins", "value": 0}
    assert of_team["pending_forfeits"] == 1


def test_forfeited_debate_takes_no_judge_or_result() -> None:
    """It will not be held, so there is nothing in it to judge."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        [debate, _] = client.post("/api/v1/rounds/1/draw").json()
        team_id = debate["team_ids"]["proposition"]
        client.put(f"/api/v1/teams/{team_id}/withdrawal", json={"round_id": 1})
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
        judge = client.patch(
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
                    },
                ],
            },
        )
        result = client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 1, "absent_team_ids": [team_id]},
        )
        saved = client.get("/api/v1/debates/1/result")

    assert judge.status_code == http.HTTPStatus.CONFLICT
    assert judge.json()["type"] == "/problems/team-withdrew"
    assert result.status_code == http.HTTPStatus.CONFLICT
    assert result.json()["type"] == "/problems/team-withdrew"
    assert saved.status_code == http.HTTPStatus.NOT_FOUND


def test_team_can_be_put_back() -> None:
    """Its debate is no longer a forfeit, so it can have a result."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        [debate, _] = client.post("/api/v1/rounds/1/draw").json()
        team_id = debate["team_ids"]["proposition"]
        client.put(f"/api/v1/teams/{team_id}/withdrawal", json={"round_id": 1})
        response = client.delete(f"/api/v1/teams/{team_id}/withdrawal")
        team = client.get(f"/api/v1/teams/{team_id}").json()
        result = client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 2, "absent_team_ids": [team_id]},
        )

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert team["withdrawal"] is None
    assert result.status_code == http.HTTPStatus.CREATED


def test_team_is_only_put_back_if_its_debate_can_have_a_room() -> None:
    """The other debate took the room of the forfeited one when it lost its own.

    Withdrawing before a later round instead puts the team back in this one.
    """
    with http_client() as client:
        _add_teams(client, rounds=2)
        [debate, other] = client.post("/api/v1/rounds/1/draw").json()
        withdrawal = f"/api/v1/teams/{debate['team_ids']['proposition']}/withdrawal"
        client.put(withdrawal, json={"round_id": 1}).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": other["room_id"], "is_available": False}]},
        ).raise_for_status()
        put_back = client.delete(withdrawal)
        withdrawn_later = client.put(withdrawal, json={"round_id": 2})

    assert put_back.status_code == http.HTTPStatus.CONFLICT
    assert put_back.json()["type"] == "/problems/room-shortage"
    assert withdrawn_later.status_code == http.HTTPStatus.CONFLICT
    assert withdrawn_later.json()["type"] == "/problems/room-shortage"


def test_team_cannot_miss_a_debate_that_was_held() -> None:
    """It can still withdraw before the next round."""
    with http_client() as client:
        _add_teams(client, rounds=2)
        [debate, _] = client.post("/api/v1/rounds/1/draw").json()
        withdrawal = f"/api/v1/teams/{debate['team_ids']['proposition']}/withdrawal"
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "wsdc_walkover",
                "revision": 0,
                "absent_team_ids": [debate["team_ids"]["opposition"]],
            },
        ).raise_for_status()
        refused = client.put(withdrawal, json={"round_id": 1})
        allowed = client.put(withdrawal, json={"round_id": 2})

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/debate-cannot-be-missed"
    assert allowed.status_code == http.HTTPStatus.CREATED


def test_british_parliamentary_team_cannot_miss_a_debate_that_is_drawn() -> None:
    """The other three still need a result, so the draw has to be deleted first."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        refused = client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        client.delete("/api/v1/rounds/1/draw").raise_for_status()
        allowed = client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/debate-cannot-be-missed"
    assert allowed.status_code == http.HTTPStatus.CREATED


@pytest.mark.parametrize(
    ("round_id", "problem"),
    [
        pytest.param(2, "/problems/elimination-round", id="elimination round"),
        pytest.param(3, "/problems/round-not-found", id="no such round"),
    ],
)
def test_team_withdraws_before_a_preliminary_round(round_id: int, problem: str) -> None:
    """A team that leaves after the preliminary rounds is taken off the break."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        response = client.put(
            "/api/v1/teams/1/withdrawal",
            json={"round_id": round_id},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


def test_rounds_that_a_team_misses_stay_the_same() -> None:
    """Team 1 misses round 2, and would miss another if round 1 came after it."""
    with http_client() as client:
        _add_teams(client, rounds=2)
        client.put("/api/v1/teams/1/withdrawal", json={"round_id": 2})
        deleted = client.delete("/api/v1/rounds/2")
        moved = client.patch("/api/v1/rounds/1", json={"sequence": 3})

    assert deleted.status_code == http.HTTPStatus.CONFLICT
    assert deleted.json()["type"] == "/problems/round-missed-by-team"
    assert moved.status_code == http.HTTPStatus.CONFLICT
    assert moved.json()["type"] == "/problems/round-missed-by-team"


def test_what_decided_the_break_is_kept_once_a_final_is_drawn() -> None:
    """The final could otherwise be between other teams than those that did best."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        client.put("/api/v1/teams/3/withdrawal", json={"round_id": 1})
        client.put("/api/v1/teams/4/withdrawal", json={"round_id": 1})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [2]},
        ).raise_for_status()
        _add_break_category(client)
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2], "ties": [[1, 2]]},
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
        client.patch("/api/v1/break-categories/1", json={"round_ids": [2]})
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        withdrawn = client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        put_back = client.delete("/api/v1/teams/3/withdrawal")
        undecided = client.delete("/api/v1/debates/1/result", params={"revision": 1})
        recounted = client.patch(
            "/api/v1/tournaments/1",
            json={"regulations": {"format": "wsdc", "ballot_count": "out_of_three"}},
        )

    assert withdrawn.json()["type"] == "/problems/later-round-drawn"
    assert put_back.json()["type"] == "/problems/later-round-drawn"
    assert undecided.json()["type"] == "/problems/later-round-drawn"
    assert recounted.json()["type"] == "/problems/ballot-count-in-use"


@pytest.mark.parametrize(
    "method",
    [
        pytest.param(http.HTTPMethod.PUT, id="put"),
        pytest.param(http.HTTPMethod.DELETE, id="delete"),
    ],
)
def test_missing_team_has_no_withdrawal(method: http.HTTPMethod) -> None:
    """Nothing has been added, so there is no team 1."""
    with http_client() as client:
        response = client.request(
            method,
            "/api/v1/teams/1/withdrawal",
            json={"round_id": 1},
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
