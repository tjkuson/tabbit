import http

from fastapi.testclient import TestClient
from inline_snapshot import snapshot

from tabbit.testing import http_client


def _draw_round(client: TestClient, *, teams: int) -> None:
    """Draw round 1 with teams of one speaker, who has their team's ID."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post("/api/v1/institutions", json={"name": "Manchester", "tournament_id": 1})
    client.post(
        "/api/v1/conflict-kinds",
        json={"name": "Former teammate", "level": "avoid", "tournament_id": 1},
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
    client.post(
        "/api/v1/speakers",
        json={"name": "Alan Turing", "team_id": 1, "institution_id": 1},
    )
    for team_id in range(2, teams + 1):
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada Lovelace", "team_id": team_id, "institution_id": None},
        )
    for room in ("Room 3.204", "Room 4.209", "Room 5.107"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _add_judge(
    client: TestClient,
    name: str,
    *,
    highest_role: str,
    base_score: int,
    institution_id: int | None,
) -> None:
    client.post(
        "/api/v1/judges",
        json={
            "name": name,
            "tournament_id": 1,
            "institution_id": institution_id,
            "highest_role": highest_role,
            "base_score": base_score,
        },
    ).raise_for_status()


def _save_result(client: TestClient, *, debate_id: int) -> None:
    """Save a result that ranks a debate's teams by their position."""
    team_ids = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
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
        f"/api/v1/debates/{debate_id}/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def _draw_later_round(client: TestClient, *, sequence: int) -> None:
    """Add and draw the next round, whose ID is its place in the sequence."""
    client.post(
        "/api/v1/rounds",
        json={"name": f"Round {sequence}", "sequence": sequence, "tournament_id": 1},
    )
    client.post(f"/api/v1/rounds/{sequence}/draw").raise_for_status()


def _put_in_the_chair(client: TestClient, *, debate_id: int, round_id: int) -> None:
    """Make judge 1, who is on no debate in the round, the chair of a debate."""
    chair = {"type": "seat", "debate_id": debate_id, "role": "chair"}
    client.patch(
        f"/api/v1/rounds/{round_id}/draw/judges",
        json={
            "moves": [
                {"judge_id": 1, "origin": {"type": "unplaced"}, "destination": chair},
            ],
        },
    ).raise_for_status()


def test_free_judges_are_proposed_for_a_debate_with_what_there_is_to_know() -> None:
    """Nobody moves, and a judge who is ruled out or not available is not proposed."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _add_judge(
            client,
            "Emmeline Pankhurst",
            highest_role="chair",
            base_score=9,
            institution_id=1,
        )
        _add_judge(
            client,
            "Mary Somerville",
            highest_role="chair",
            base_score=7,
            institution_id=None,
        )
        _add_judge(
            client,
            "Rosalind Franklin",
            highest_role="panellist",
            base_score=8,
            institution_id=None,
        )
        _add_judge(
            client,
            "Dorothy Hodgkin",
            highest_role="trainee",
            base_score=3,
            institution_id=None,
        )
        _add_judge(
            client,
            "Ivana Horvat",
            highest_role="chair",
            base_score=10,
            institution_id=None,
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 3,
                    "speaker_id": 2,
                },
            },
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 5, "is_available": False}]},
        )
        response = client.get("/api/v1/rounds/1/draw/judges/proposal")
        places = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == snapshot(
        {
            "debate_ids_by_importance": [[1]],
            "moves": [
                {
                    "judge_id": 2,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
                    "accepting": [],
                },
                {
                    "judge_id": 3,
                    "origin": {"type": "unplaced"},
                    "destination": {
                        "type": "seat",
                        "debate_id": 1,
                        "role": "panellist",
                    },
                    "accepting": [
                        {
                            "type": "with_speaker",
                            "speaker_id": 2,
                            "level": "avoid",
                            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
                        }
                    ],
                },
                {
                    "judge_id": 4,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": "trainee"},
                    "accepting": [],
                },
            ],
            "judged_before": [],
            "passed_over": [
                {
                    "debate_id": 1,
                    "judge_id": 1,
                    "conflicts": [
                        {
                            "type": "with_speaker",
                            "judge_id": 1,
                            "speaker_id": 1,
                            "team_id": 1,
                            "level": "never",
                            "reason": {"type": "same_institution", "institution_id": 1},
                        }
                    ],
                    "chair_conflicts_if_swapped": [],
                }
            ],
            "left_out_judge_ids": [1],
        }
    )
    assert {judge["place"]["type"] for judge in places} == {"unplaced"}


def test_proposed_moves_are_made_when_they_are_sent_back_as_they_are() -> None:
    """They accept a conflict with a speaker and one between the judges themselves."""
    with http_client() as client:
        _draw_round(client, teams=4)
        client.post(
            "/api/v1/institutions",
            json={"name": "Imperial", "tournament_id": 1},
        )
        _add_judge(
            client,
            "Mary Somerville",
            highest_role="chair",
            base_score=7,
            institution_id=2,
        )
        _add_judge(
            client,
            "Rosalind Franklin",
            highest_role="panellist",
            base_score=8,
            institution_id=2,
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 2,
                    "speaker_id": 2,
                },
            },
        ).raise_for_status()
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()
        moved = client.post(
            "/api/v1/rounds/1/draw/judges/proposal",
            json={"moves": proposal["moves"]},
        )
        after = client.get("/api/v1/rounds/1/draw/judges/proposal").json()

    accepting = {
        move["judge_id"]: [accepted["type"] for accepted in move["accepting"]]
        for move in proposal["moves"]
    }
    places = {judge["judge_id"]: judge["place"] for judge in moved.json()}
    assert accepting == {1: ["with_judge"], 2: ["with_speaker", "with_judge"]}
    assert moved.status_code == http.HTTPStatus.OK
    assert places == {
        1: {"type": "seat", "debate_id": 1, "role": "chair"},
        2: {"type": "seat", "debate_id": 1, "role": "panellist"},
    }
    assert after["moves"] == []


def test_proposed_moves_are_made_whatever_order_their_conflicts_are_in() -> None:
    """The conflicts that a move accepts are a set, so a client can reorder them."""
    with http_client() as client:
        _draw_round(client, teams=4)
        client.post(
            "/api/v1/institutions",
            json={"name": "Imperial", "tournament_id": 1},
        )
        _add_judge(
            client,
            "Dorothy Hodgkin",
            highest_role="chair",
            base_score=7,
            institution_id=2,
        )
        _add_judge(
            client,
            "Rosalind Franklin",
            highest_role="panellist",
            base_score=8,
            institution_id=2,
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 2,
                    "speaker_id": 2,
                },
            },
        ).raise_for_status()
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()
        reordered = [
            {**move, "accepting": list(reversed(move["accepting"]))}
            for move in proposal["moves"]
        ]
        moved = client.post(
            "/api/v1/rounds/1/draw/judges/proposal",
            json={"moves": reordered},
        )

    assert reordered != proposal["moves"]
    assert moved.status_code == http.HTTPStatus.OK


def test_proposal_that_moves_nobody_can_be_sent_back() -> None:
    """A client can send back whatever it was given, even when no judge is free."""
    with http_client() as client:
        _draw_round(client, teams=4)
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()
        response = client.post(
            "/api/v1/rounds/1/draw/judges/proposal",
            json={"moves": proposal["moves"]},
        )

    assert proposal["moves"] == []
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == []


def test_proposed_moves_are_not_made_once_the_proposal_has_changed() -> None:
    """A debate that has been held since gets nobody, and the refusal says so."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _add_judge(
            client,
            "Mary Somerville",
            highest_role="chair",
            base_score=7,
            institution_id=None,
        )
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()
        _save_result(client, debate_id=1)
        response = client.post(
            "/api/v1/rounds/1/draw/judges/proposal",
            json={"moves": proposal["moves"]},
        )
        places = client.get("/api/v1/rounds/1/draw/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "type": "/problems/proposal-out-of-date",
        "title": "These are not the moves that are proposed now.",
        "status": http.HTTPStatus.CONFLICT,
        "proposal": {
            "debate_ids_by_importance": [],
            "moves": [],
            "judged_before": [],
            "passed_over": [],
            "left_out_judge_ids": [1],
        },
    }
    assert [judge["place"] for judge in places] == [{"type": "unplaced"}]


def test_judge_who_would_judge_a_team_again_is_pointed_out() -> None:
    """It says how often they have, and a judge as strong who has not chairs."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _add_judge(
            client,
            "Mary Somerville",
            highest_role="chair",
            base_score=8,
            institution_id=None,
        )
        _add_judge(
            client,
            "Rosalind Franklin",
            highest_role="chair",
            base_score=8,
            institution_id=None,
        )
        _put_in_the_chair(client, debate_id=1, round_id=1)
        _save_result(client, debate_id=1)
        _draw_later_round(client, sequence=2)
        _put_in_the_chair(client, debate_id=2, round_id=2)
        _save_result(client, debate_id=2)
        _draw_later_round(client, sequence=3)
        proposal = client.get("/api/v1/rounds/3/draw/judges/proposal").json()

    destinations = {move["judge_id"]: move["destination"] for move in proposal["moves"]}
    assert proposal["judged_before"] == [
        {"judge_id": 1, "team_id": 1, "times": 2},
        {"judge_id": 1, "team_id": 2, "times": 2},
        {"judge_id": 1, "team_id": 3, "times": 2},
        {"judge_id": 1, "team_id": 4, "times": 2},
    ]
    assert destinations == {
        1: {"type": "seat", "debate_id": 3, "role": "panellist"},
        2: {"type": "seat", "debate_id": 3, "role": "chair"},
    }


def test_debate_whose_teams_have_done_best_gets_the_strongest_chair() -> None:
    """The team that won a debate in round 1 is in round 2's most important debate."""
    with http_client() as client:
        _draw_round(client, teams=8)
        _save_result(client, debate_id=1)
        _save_result(client, debate_id=2)
        _draw_later_round(client, sequence=2)
        _add_judge(
            client,
            "Mary Somerville",
            highest_role="chair",
            base_score=7,
            institution_id=None,
        )
        _add_judge(
            client,
            "Rosalind Franklin",
            highest_role="chair",
            base_score=9,
            institution_id=None,
        )
        winner = client.get("/api/v1/debates/1").json()["team_ids"][
            "opening_government"
        ]
        debates = client.get(
            "/api/v1/debates", params={"tournament_id": 1, "round_id": 2}
        ).json()
        proposal = client.get("/api/v1/rounds/2/draw/judges/proposal").json()

    [top] = [
        debate["id"] for debate in debates if winner in debate["team_ids"].values()
    ]
    destinations = {move["judge_id"]: move["destination"] for move in proposal["moves"]}
    assert proposal["debate_ids_by_importance"][0] == [top]
    assert destinations[2] == {"type": "seat", "debate_id": top, "role": "chair"}


def test_judges_are_proposed_by_their_score_in_the_round() -> None:
    """Judge 1 starts below judge 2, and is above them after round 1."""
    with http_client() as client:
        _draw_round(client, teams=4)
        _add_judge(
            client,
            "Emmeline Pankhurst",
            highest_role="chair",
            base_score=6,
            institution_id=None,
        )
        _add_judge(
            client,
            "Ivana Horvat",
            highest_role="chair",
            base_score=7,
            institution_id=None,
        )
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 9})
        first_round = client.get("/api/v1/rounds/1/draw/judges/proposal").json()
        _save_result(client, debate_id=1)
        _draw_later_round(client, sequence=2)
        second_round = client.get("/api/v1/rounds/2/draw/judges/proposal").json()

    assert first_round["moves"] == [
        {
            "judge_id": 1,
            "origin": {"type": "unplaced"},
            "destination": {"type": "seat", "debate_id": 1, "role": "panellist"},
            "accepting": [],
        },
        {
            "judge_id": 2,
            "origin": {"type": "unplaced"},
            "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
            "accepting": [],
        },
    ]
    assert second_round["moves"] == [
        {
            "judge_id": 1,
            "origin": {"type": "unplaced"},
            "destination": {"type": "seat", "debate_id": 2, "role": "chair"},
            "accepting": [],
        },
        {
            "judge_id": 2,
            "origin": {"type": "unplaced"},
            "destination": {"type": "seat", "debate_id": 2, "role": "panellist"},
            "accepting": [],
        },
    ]


def test_debates_that_are_level_are_listed_together_in_the_order_of_their_rooms() -> (
    None
):
    """Neither is more important than the other, as no team has a point yet."""
    with http_client() as client:
        _draw_round(client, teams=8)
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        ).raise_for_status()
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()

    assert proposal["debate_ids_by_importance"] == [[2, 1]]


def test_debates_of_an_elimination_round_are_as_important_as_each_other() -> None:
    """Team points only decide which debate matters more in a preliminary round."""
    with http_client() as client:
        _draw_round(client, teams=8)
        _save_result(client, debate_id=1)
        _save_result(client, debate_id=2)
        standings = client.get("/api/v1/tournaments/1/team-standings").json()
        best_first = [standing["team_id"] for standing in standings]
        for name, sequence in [("Open", 1), ("Novice", 2)]:
            client.post(
                "/api/v1/break-categories",
                json={
                    "name": name,
                    "tournament_id": 1,
                    "sequence": sequence,
                    "size": 4,
                    "multiple_breaks": "forbidden",
                    "eligibility": {"type": "every_team"},
                },
            )
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": best_first[:4], "ties": [best_first[:4]]},
        ).raise_for_status()
        client.put(
            "/api/v1/break-categories/2/break",
            json={"team_ids": best_first[4:], "ties": [best_first[4:]]},
        ).raise_for_status()
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Finals",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.patch("/api/v1/break-categories/1", json={"round_ids": [2]})
        client.patch("/api/v1/break-categories/2", json={"round_ids": [2]})
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        proposal = client.get("/api/v1/rounds/2/draw/judges/proposal").json()

    assert proposal["debate_ids_by_importance"] == [[3, 4]]


def test_round_without_a_draw_has_no_proposal() -> None:
    """There are no debates to put judges on until the round is drawn."""
    chair = {
        "judge_id": 1,
        "origin": {"type": "unplaced"},
        "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
    }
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
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal")
        moved = client.post(
            "/api/v1/rounds/1/draw/judges/proposal",
            json={"moves": [chair]},
        )

    assert proposal.status_code == http.HTTPStatus.NOT_FOUND
    assert moved.status_code == http.HTTPStatus.NOT_FOUND
