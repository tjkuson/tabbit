import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams_and_rounds(client: TestClient, *, teams: int) -> None:
    """Add a tournament with two rounds, and teams that have one speaker each.

    Each speaker's ID is the same as their team's.
    """
    client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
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


def _save_ballots(client: TestClient) -> None:
    """Save a ballot for every debate in Round 1."""
    debates = client.get("/api/v1/debates", params={"round_id": 1}).json()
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
            f"/api/v1/debates/{debate['id']}/ballot",
            json={"revision": 0, "speeches": speeches},
        ).raise_for_status()


def test_team_that_has_left_is_not_drawn() -> None:
    """Teams that go home after Round 1 keep the points that they won in it."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=8)
        client.post("/api/v1/rounds/1/draw")
        _save_ballots(client)
        before = client.get("/api/v1/tournaments/1/standings").json()
        for team_id in (1, 2, 3, 4):
            client.put(
                f"/api/v1/rounds/2/teams/{team_id}",
                json={"is_available": False},
            )
        drawn = client.post("/api/v1/rounds/2/draw")
        after = client.get("/api/v1/tournaments/1/standings").json()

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
        _save_ballots(client)
        for name in ("Zagreb A", "Zagreb B", "Zagreb C", "Zagreb D"):
            client.post("/api/v1/teams", json={"name": name, "tournament_id": 1})
        teams = client.get("/api/v1/rounds/1/teams").json()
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
        drawn = client.put("/api/v1/rounds/1/teams/1", json={"is_available": False})
        later = client.put("/api/v1/rounds/2/teams/1", json={"is_available": False})
        teams = client.get("/api/v1/rounds/1/teams").json()

    assert drawn.status_code == http.HTTPStatus.CONFLICT
    assert later.status_code == http.HTTPStatus.NO_CONTENT
    assert teams[0] == {"team_id": 1, "is_available": True}


def test_round_starts_with_the_teams_of_the_one_before() -> None:
    """A team that has gone home does not come back when a round is added."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=2)
        client.put("/api/v1/rounds/2/teams/1", json={"is_available": False})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        teams = client.get("/api/v1/rounds/3/teams").json()

    assert teams == [
        {"team_id": 1, "is_available": False},
        {"team_id": 2, "is_available": True},
    ]


def test_round_only_has_teams_from_its_own_tournament() -> None:
    """Another tournament's team is not found in the round."""
    with http_client() as client:
        _add_teams_and_rounds(client, teams=1)
        client.post("/api/v1/tournaments", json={"name": "Zagreb Open", "slug": "zg"})
        client.post("/api/v1/teams", json={"name": "Zagreb A", "tournament_id": 2})
        changed = client.put("/api/v1/rounds/1/teams/2", json={"is_available": False})
        teams = client.get("/api/v1/rounds/1/teams").json()

    assert changed.status_code == http.HTTPStatus.NOT_FOUND
    assert [team["team_id"] for team in teams] == [1]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (http.HTTPMethod.GET, "/api/v1/rounds/1/teams", None),
        (http.HTTPMethod.PUT, "/api/v1/rounds/1/teams/1", {"is_available": True}),
    ],
)
def test_missing_round_has_no_teams(
    method: http.HTTPMethod,
    path: str,
    body: dict[str, bool] | None,
) -> None:
    """The teams of a round that does not exist cannot be listed or changed."""
    with http_client() as client:
        response = client.request(method, path, json=body)

    assert response.json() == {"detail": "Round not found."}
    assert response.status_code == http.HTTPStatus.NOT_FOUND
