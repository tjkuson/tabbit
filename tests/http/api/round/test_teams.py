import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams_and_rounds(client: TestClient, *, teams: int) -> None:
    """Add a tournament with two rounds, and teams that have one speaker each."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "iv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Emmeline", "team_id": team_id, "institution_id": None},
        )
    for room in ("Room 3.204", "Room 4.209"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    for sequence in (1, 2):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )


def _save_results(client: TestClient) -> None:
    """Save a result for every debate in Round 1."""
    debates = client.get(
        "/api/v1/debates", params={"tournament_id": 1, "round_id": 1}
    ).json()
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    for debate in debates:
        speeches = {
            position: [{"speaker_id": team_id, "points": points[position]}] * 2
            for position, team_id in debate["team_ids"].items()
        }
        client.put(
            f"/api/v1/debates/{debate['id']}/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "ranking": [*points],
                "speeches": speeches,
            },
        ).raise_for_status()


def test_team_that_has_left_is_not_drawn() -> None:
    """Teams that go home after Round 1 keep the points that they won in it."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=8)
        client.post("/api/v1/rounds/1/draw")
        _save_results(client)
        before = client.get("/api/v1/tournaments/1/team-standings").json()
        for team_id in (1, 2, 3, 4):
            client.patch(
                "/api/v1/rounds/2/availability",
                json={"teams": [{"team_id": team_id, "is_available": False}]},
            )
        drawn = client.post("/api/v1/rounds/2/draw")
        after = client.get("/api/v1/tournaments/1/team-standings").json()

    [debate] = drawn.json()
    assert drawn.status_code == http.HTTPStatus.CREATED
    assert sorted(debate["team_ids"].values()) == [5, 6, 7, 8]
    assert len(after) == 8
    assert after == before


def test_late_team_joins_the_next_round() -> None:
    """Teams that are added after Round 1 is drawn have missed it."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=4)
        client.post("/api/v1/rounds/1/draw")
        _save_results(client)
        for name in ("Zagreb A", "Zagreb B", "Zagreb C", "Zagreb D"):
            client.post("/api/v1/teams", json={"name": name, "tournament_id": 1})
        teams = client.get("/api/v1/rounds/1/availability").json()["teams"]
        drawn = client.post("/api/v1/rounds/2/draw")

    available = [team["team_id"] for team in teams if team["is_available"]]
    assert available == [1, 2, 3, 4]
    assert len(teams) == 8
    assert len(drawn.json()) == 2


def test_teams_of_a_drawn_round_do_not_change() -> None:
    """They are in its debates already, but they can still miss the next round."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=4)
        client.post("/api/v1/rounds/1/draw")
        drawn = client.patch(
            "/api/v1/rounds/1/availability",
            json={"teams": [{"team_id": 1, "is_available": False}]},
        )
        later = client.patch(
            "/api/v1/rounds/2/availability",
            json={"teams": [{"team_id": 1, "is_available": False}]},
        )
        teams = client.get("/api/v1/rounds/1/availability").json()["teams"]

    assert drawn.status_code == http.HTTPStatus.CONFLICT
    assert later.status_code == http.HTTPStatus.OK
    assert teams[0]["is_available"]


def test_round_starts_with_the_teams_of_the_one_before() -> None:
    """A team that has gone home does not come back when a round is added."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=2)
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"teams": [{"team_id": 1, "is_available": False}]},
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        teams = client.get("/api/v1/rounds/3/availability").json()["teams"]

    assert teams == [
        {"team_id": 1, "is_available": False, "has_withdrawn": False},
        {"team_id": 2, "is_available": True, "has_withdrawn": False},
    ]
