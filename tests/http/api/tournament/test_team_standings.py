import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_teams(client: TestClient) -> None:
    """Create a tournament with four teams and a room."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "format": "british_parliamentary",
        },
    )
    for team_id in range(1, 5):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Emmeline", "team_id": team_id, "institution_id": None},
        )
    client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 1})


def _draw_round(client: TestClient, sequence: int) -> None:
    """Draw a round with one debate. The ID of each is the sequence."""
    client.post(
        "/api/v1/rounds",
        json={
            "name": f"Round {sequence}",
            "sequence": sequence,
            "tournament_id": 1,
        },
    )
    client.post(f"/api/v1/rounds/{sequence}/draw")


def _save_result(
    client: TestClient,
    debate_id: int,
    points: dict[int, tuple[int, int]],
    revision: int = 0,
) -> None:
    """Save a result using the points for each team's two speeches."""
    debate = client.get(f"/api/v1/debates/{debate_id}").json()
    speeches = {
        position: [
            {"speaker_id": team_id, "points": speech_points}
            for speech_points in points[team_id]
        ]
        for position, team_id in debate["team_ids"].items()
    }
    response = client.put(
        f"/api/v1/debates/{debate_id}/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": revision,
            "speeches": speeches,
        },
    )
    response.raise_for_status()


def test_standings_add_up_rounds() -> None:
    """Standings cover every round, whichever positions the teams were in."""
    with http_client() as client:
        _create_teams(client)
        _draw_round(client, 1)
        _save_result(
            client,
            debate_id=1,
            points={1: (80, 81), 2: (75, 76), 3: (70, 71), 4: (65, 66)},
        )
        _draw_round(client, 2)
        _save_result(
            client,
            debate_id=2,
            points={1: (75, 75), 2: (80, 82), 3: (65, 65), 4: (70, 71)},
        )
        response = client.get("/api/v1/tournaments/1/team-standings")

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == [
        {
            "type": "british_parliamentary",
            "rank": 1,
            "team_id": 2,
            "team_points": 5,
            "speaker_points": 313,
            "firsts": 1,
            "seconds": 1,
            "draw_strength": 14,
        },
        {
            "type": "british_parliamentary",
            "rank": 2,
            "team_id": 1,
            "team_points": 5,
            "speaker_points": 311,
            "firsts": 1,
            "seconds": 1,
            "draw_strength": 14,
        },
        {
            "type": "british_parliamentary",
            "rank": 3,
            "team_id": 4,
            "team_points": 1,
            "speaker_points": 272,
            "firsts": 0,
            "seconds": 0,
            "draw_strength": 22,
        },
        {
            "type": "british_parliamentary",
            "rank": 4,
            "team_id": 3,
            "team_points": 1,
            "speaker_points": 271,
            "firsts": 0,
            "seconds": 0,
            "draw_strength": 22,
        },
    ]


def test_correction_changes_standings() -> None:
    """Only the latest result for a debate counts."""
    with http_client() as client:
        _create_teams(client)
        _draw_round(client, 1)
        _save_result(
            client,
            debate_id=1,
            points={1: (80, 80), 2: (75, 75), 3: (70, 70), 4: (65, 65)},
        )
        saved = client.get("/api/v1/debates/1/result").json()
        _save_result(
            client,
            debate_id=1,
            points={1: (60, 60), 2: (75, 75), 3: (70, 70), 4: (65, 65)},
            revision=saved["revision"],
        )
        standings = client.get("/api/v1/tournaments/1/team-standings").json()

    assert [team["team_id"] for team in standings] == [2, 3, 4, 1]
    assert [team["team_points"] for team in standings] == [3, 2, 1, 0]


def test_elimination_rounds_do_not_count_towards_the_standings() -> None:
    """The team that wins the final keeps the rank that it broke with."""
    with http_client() as client:
        _create_teams(client)
        _draw_round(client, 1)
        _save_result(
            client,
            debate_id=1,
            points={1: (80, 81), 2: (75, 76), 3: (70, 71), 4: (65, 66)},
        )
        before = client.get("/api/v1/tournaments/1/team-standings").json()
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Open",
                "tournament_id": 1,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
            },
        )
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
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
        client.post("/api/v1/rounds/2/draw")
        client.put(
            "/api/v1/debates/2/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["closing_opposition"],
            },
        ).raise_for_status()
        after = client.get("/api/v1/tournaments/1/team-standings").json()

    assert [standing["team_id"] for standing in before] == [1, 2, 3, 4]
    assert after == before


def test_teams_are_level_before_any_results() -> None:
    """A debate adds nothing to the standings until its result is saved."""
    with http_client() as client:
        _create_teams(client)
        _draw_round(client, 1)
        standings = client.get("/api/v1/tournaments/1/team-standings").json()

    assert [(team["rank"], team["team_points"]) for team in standings] == [
        (1, 0),
        (1, 0),
        (1, 0),
        (1, 0),
    ]


def test_standings_leave_out_other_tournaments() -> None:
    """Teams and results from another tournament do not appear."""
    with http_client() as client:
        _create_teams(client)
        _draw_round(client, 1)
        _save_result(
            client,
            debate_id=1,
            points={1: (80, 80), 2: (75, 75), 3: (70, 70), 4: (65, 65)},
        )
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "format": "british_parliamentary",
            },
        )
        client.post("/api/v1/teams", json={"name": "Team 5", "tournament_id": 2})
        standings = client.get("/api/v1/tournaments/2/team-standings").json()

    assert [(team["team_id"], team["team_points"]) for team in standings] == [(5, 0)]


def test_missing_tournament_has_no_standings() -> None:
    """Getting the standings of a missing tournament returns 404."""
    with http_client() as client:
        response = client.get("/api/v1/tournaments/1/team-standings")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Tournament not found."
