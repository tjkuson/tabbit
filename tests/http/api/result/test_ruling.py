import http

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, format_: str, *names: str) -> None:
    """Start a tournament with these teams, and one judge."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Open",
            "slug": "open",
            "regulations": {"format": format_},
        },
    )
    for name in names:
        client.post("/api/v1/teams", json={"name": name, "tournament_id": 1})
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/judges",
        json={
            "name": "Dorothy Hodgkin",
            "tournament_id": 1,
            "institution_id": None,
            "highest_role": "chair",
            "base_score": 8,
        },
    ).raise_for_status()


def _draw_round(client: TestClient) -> None:
    """Draw Round 1, which is one debate with the judge in the chair."""
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/tournaments/1/preliminary-draw")
    client.post("/api/v1/rounds/1/draw")
    client.patch(
        "/api/v1/rounds/1/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": 1,
                    "origin": {"type": "unplaced"},
                    "destination": {"type": "seat", "debate_id": 1, "role": "chair"},
                },
            ],
        },
    ).raise_for_status()


def _draw_final(client: TestClient, *, teams: int) -> None:
    """Draw a final between the first of the teams."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": teams,
            "multiple_breaks": "forbidden",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": [*range(1, teams + 1)], "ties": [[*range(1, teams + 1)]]},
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


def _rule(client: TestClient, winning_team_ids: list[int]) -> httpx2.Response:
    """Rule on debate 1 as it is now."""
    debate = client.get("/api/v1/debates/1").json()
    return client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "ruling",
            "revision": debate["revision"],
            "winning_team_ids": winning_team_ids,
            "reason": "Zagreb missed their train.",
        },
    )


def _list_ranks(client: TestClient) -> list[tuple[int, int]]:
    standings = client.get("/api/v1/tournaments/1/team-standings").json()
    return [(standing["team_id"], standing["rank"]) for standing in standings]


@pytest.mark.parametrize("format_", ["wsdc", "australs"])
def test_team_wins_a_debate_that_no_panel_decided(format_: str) -> None:
    with http_client() as client:
        _add_teams(client, format_, "Manchester", "Zagreb")
        _draw_round(client)
        response = _rule(client, [1])
        saved = client.get("/api/v1/debates/1/result").json()
        debate = client.get("/api/v1/debates/1").json()
        ranks = _list_ranks(client)

    team_results = sorted(debate["team_results"], key=str)
    assert response.status_code == http.HTTPStatus.CREATED
    assert saved["winning_team_ids"] == [1]
    assert saved["reason"] == "Zagreb missed their train."
    assert debate["status"] == "held"
    assert team_results == [
        {"type": "ruling", "team_id": 1, "has_won": True},
        {"type": "ruling", "team_id": 2, "has_won": False},
    ]
    assert ranks == [(1, 1), (2, 2)]


@pytest.mark.parametrize(
    ("format_", "teams"),
    [
        ("british_parliamentary", ["Manchester", "Imperial", "Oxford", "Zagreb"]),
        ("wsdc", ["Manchester", "Zagreb"]),
        ("australs", ["Manchester", "Zagreb"]),
    ],
)
def test_debate_does_not_count_if_nobody_wins_it(
    format_: str,
    teams: list[str],
) -> None:
    """It is over, and every team is where it was."""
    with http_client() as client:
        _add_teams(client, format_, *teams)
        _draw_round(client)
        response = _rule(client, [])
        debate = client.get("/api/v1/debates/1").json()
        ranks = _list_ranks(client)

    assert response.status_code == http.HTTPStatus.CREATED
    assert debate["status"] == "held"
    assert debate["team_results"] == []
    assert {rank for _, rank in ranks} == {1}


def test_next_round_is_drawn_after_a_ruling() -> None:
    """Without a result, the debate would hold up the rest of the tournament."""
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        _draw_round(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        refused = client.post("/api/v1/rounds/2/draw")
        _rule(client, []).raise_for_status()
        response = client.post("/api/v1/rounds/2/draw")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert response.status_code == http.HTTPStatus.CREATED


def test_both_teams_can_win_a_preliminary_debate() -> None:
    """Neither of them was at fault."""
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        _draw_round(client)
        _rule(client, [1, 2]).raise_for_status()
        standings = client.get("/api/v1/tournaments/1/team-standings").json()

    assert [standing["scores"][0] for standing in standings] == [
        {"measure": "wins", "value": 1},
        {"measure": "wins", "value": 1},
    ]


def test_ranked_debate_has_no_winner() -> None:
    """A ruling cannot make up the places of the other three teams."""
    with http_client() as client:
        _add_teams(
            client,
            "british_parliamentary",
            "Manchester",
            "Imperial",
            "Oxford",
            "Zagreb",
        )
        _draw_round(client)
        response = _rule(client, [1])

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/nobody-wins"


@pytest.mark.parametrize(
    ("format_", "teams"),
    [("british_parliamentary", 4), ("wsdc", 2), ("australs", 2)],
)
def test_team_wins_a_final_that_no_panel_decided(format_: str, teams: int) -> None:
    """The teams of the last two have not tossed for sides, and need not."""
    names = ["Manchester", "Zagreb", "Imperial", "Oxford"][:teams]
    with http_client() as client:
        _add_teams(client, format_, *names)
        _draw_final(client, teams=teams)
        without_winner = _rule(client, [])
        response = _rule(client, [1])
        debate = client.get("/api/v1/debates/1").json()

    [winner] = [result for result in debate["team_results"] if result["has_won"]]
    assert without_winner.status_code == http.HTTPStatus.CONFLICT
    assert without_winner.json()["type"] == "/problems/advancing-count-mismatch"
    assert response.status_code == http.HTTPStatus.CREATED
    assert winner["team_id"] == 1


@pytest.mark.parametrize("format_", ["wsdc", "australs"])
def test_team_wins_a_final_by_ruling_after_the_toss(format_: str) -> None:
    """The debate may have begun, and then the ballots been lost."""
    with http_client() as client:
        _add_teams(client, format_, "Manchester", "Zagreb")
        _draw_final(client, teams=2)
        client.put(
            "/api/v1/debates/1/toss",
            json={"revision": 0, "first_team_id": 2},
        ).raise_for_status()
        without_winner = _rule(client, [])
        response = _rule(client, [1])

    assert without_winner.status_code == http.HTTPStatus.CONFLICT
    assert without_winner.json()["type"] == "/problems/advancing-count-mismatch"
    assert response.status_code == http.HTTPStatus.CREATED


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"winning_team_ids": [1, 1]}, id="team that wins twice"),
        pytest.param({"reason": " "}, id="no reason"),
        pytest.param({"reason": "\x1f"}, id="reason that nobody can see"),
    ],
)
def test_ruling_is_complete(change: dict[str, object]) -> None:
    ruling = {
        "type": "ruling",
        "revision": 0,
        "winning_team_ids": [1],
        "reason": "Zagreb missed their train.",
    }
    with http_client() as client:
        response = client.put("/api/v1/debates/1/result", json=ruling | change)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


def test_feedback_counts_but_is_not_owed_after_a_ruling() -> None:
    """The debate may have been held, and then the ballots lost."""
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        _draw_round(client)
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 1},
                "judge_id": 1,
                "score": 8,
                "comments": "Clear.",
            },
        ).raise_for_status()
        ruling = _rule(client, [1])
        given = client.get("/api/v1/feedback", params={"tournament_id": 1}).json()
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert ruling.status_code == http.HTTPStatus.CREATED
    assert [piece["is_taken"] for piece in given] == [True]
    assert missing == []


def test_deleted_ruling_leaves_the_debate_to_be_held() -> None:
    with http_client() as client:
        _add_teams(client, "wsdc", "Manchester", "Zagreb")
        _draw_round(client)
        _rule(client, [1]).raise_for_status()
        response = client.delete("/api/v1/debates/1/result", params={"revision": 1})
        debate = client.get("/api/v1/debates/1").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debate["status"] == "to_be_held"
