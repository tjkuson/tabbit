import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_first_round(client: TestClient, *, teams: int, rounds: int) -> None:
    """Draw round 1 of a break of every team, which is a final or two semi-finals."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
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
        json={
            "team_ids": list(range(1, teams + 1)),
            "ties": [list(range(1, teams + 1))],
        },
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
    client.patch(
        "/api/v1/break-categories/1",
        json={"round_ids": list(range(1, rounds + 1))},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def test_elimination_result_names_the_teams_that_advance() -> None:
    """Two teams advance from a semi-final, and its result gives nobody points."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == {
        "type": "british_parliamentary_elimination",
        "revision": 1,
        "advancing": ["opening_government", "closing_opposition"],
    }


def test_debate_says_which_teams_advance() -> None:
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        ).raise_for_status()
        debate = client.get("/api/v1/debates/1").json()

    advancing = {
        result["team_id"] for result in debate["team_results"] if result["is_advancing"]
    }
    assert len(debate["team_results"]) == 4
    assert advancing == {debate["team_ids"]["opening_government"]}


def test_correction_replaces_the_teams_that_advance() -> None:
    """A result is corrected by sending other teams with the revision that it has."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 1,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.OK
    assert saved == {
        "type": "british_parliamentary_elimination",
        "revision": 2,
        "advancing": ["opening_government", "opening_opposition"],
    }


def test_old_result_that_is_sent_again_after_a_correction_is_refused() -> None:
    """Somebody else has changed it, and then changed it back, since it was sent."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        for revision, winner in enumerate(
            ("opening_government", "opening_opposition", "opening_government"),
        ):
            client.put(
                "/api/v1/debates/1/result",
                json={
                    "type": "british_parliamentary_elimination",
                    "revision": revision,
                    "advancing": [winner],
                },
            ).raise_for_status()
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"


def test_sending_the_same_result_twice_saves_it_once() -> None:
    """A result that is sent again, as after a lost connection, is not a correction."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.OK
    assert saved == {
        "type": "british_parliamentary_elimination",
        "revision": 1,
        "advancing": ["opening_government"],
    }


def test_one_team_cannot_advance_alone_from_a_semi_final() -> None:
    """The refusal says how many teams go through to the next round."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government"],
            },
        )
        missing = client.get("/api/v1/debates/1/result")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/advancing-count-mismatch"
    assert response.json()["advancing_count"] == 2
    assert missing.status_code == http.HTTPStatus.NOT_FOUND


def test_final_has_one_winner() -> None:
    """Two teams cannot both win the tournament."""
    with http_client() as client:
        _draw_first_round(client, teams=4, rounds=1)
        shared = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        won = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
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
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 0,
                "advancing": ["opening_government", "opening_government"],
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "british_parliamentary_elimination", "advancing"]


def test_result_stays_once_the_next_round_is_drawn_from_it() -> None:
    """The final would have a team that no longer advanced from its semi-final."""
    with http_client() as client:
        _draw_first_round(client, teams=8, rounds=2)
        for debate_id in (1, 2):
            client.put(
                f"/api/v1/debates/{debate_id}/result",
                json={
                    "type": "british_parliamentary_elimination",
                    "revision": 0,
                    "advancing": ["opening_government", "closing_opposition"],
                },
            )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_elimination",
                "revision": 1,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )
        deletion = client.delete("/api/v1/debates/1/result", params={"revision": 1})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"
    assert deletion.status_code == http.HTTPStatus.CONFLICT
    assert deletion.json()["type"] == "/problems/later-round-drawn"


def test_elimination_debate_cannot_have_a_result_with_speaker_points() -> None:
    """A result that ranks four teams does not say which of them go through."""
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
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "ranking": [*points],
                "speeches": speeches,
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/result-kind-mismatch"
