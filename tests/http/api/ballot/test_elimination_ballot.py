import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_first_round(client: TestClient, *, teams: int, rounds: int) -> None:
    """Draw round 1 of a break of every team, which is a final or two semi-finals."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada", "team_id": team_id, "institution_id": None},
        )
    for room in ("Room 3.204", "Room 4.209"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": teams,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": list(range(1, teams + 1))},
    )
    for sequence in range(1, rounds + 1):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Elimination round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
    client.put(
        "/api/v1/break-categories/1/rounds",
        json={"round_ids": list(range(1, rounds + 1))},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def test_elimination_ballot_names_the_teams_that_advance() -> None:
    """Two teams advance from a semi-final, and its ballot gives nobody points."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == {
        "type": "elimination",
        "revision": 1,
        "advancing": ["opening_government", "closing_opposition"],
    }


def test_correction_replaces_the_teams_that_advance() -> None:
    """A ballot is corrected by sending other teams with the revision that it has."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 1,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert saved == {
        "type": "elimination",
        "revision": 2,
        "advancing": ["opening_government", "opening_opposition"],
    }


def test_sending_the_same_ballot_twice_saves_it_once() -> None:
    """A ballot that is sent again, as after a lost connection, is not a correction."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert saved == {
        "type": "elimination",
        "revision": 1,
        "advancing": ["opening_government"],
    }


def test_one_team_cannot_advance_alone_from_a_semi_final() -> None:
    """The refusal says how many teams go through to the next round."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        missing = client.get("/api/v1/debates/1/ballot")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/advancing-count-mismatch"
    assert response.json()["advancing_count"] == 2
    assert missing.status_code == http.HTTPStatus.NOT_FOUND


def test_final_has_one_winner() -> None:
    """Two teams cannot both win the tournament."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        shared = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        won = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["closing_opposition"],
            },
        )

    assert shared.status_code == http.HTTPStatus.CONFLICT
    assert shared.json()["advancing_count"] == 1
    assert won.status_code == http.HTTPStatus.CREATED


def test_team_cannot_advance_twice() -> None:
    """Naming a position twice is a mistake, and not a way to name one winner."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government", "opening_government"],
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "elimination", "advancing"]


def test_ballot_cannot_change_once_the_next_round_is_drawn() -> None:
    """The final would have a team that no longer advanced from its semi-final."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        for debate_id in (1, 2):
            client.put(
                f"/api/v1/debates/{debate_id}/ballot",
                json={
                    "type": "elimination",
                    "revision": 0,
                    "advancing": ["opening_government", "closing_opposition"],
                },
            )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 1,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"


def test_elimination_debate_cannot_have_a_ballot_with_speaker_points() -> None:
    """A ballot that ranks four teams does not say which of them go through."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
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
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/ballot-kind-mismatch"


def test_preliminary_debate_cannot_have_an_elimination_ballot() -> None:
    """The standings need the rank and the speaker points of every team."""
    with http_client() as client:
        client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
        for team_id in (1, 2, 3, 4):
            client.post(
                "/api/v1/teams",
                json={"name": f"Manchester {team_id}", "tournament_id": 1},
            )
        client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/ballot-kind-mismatch"
