import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_round(client: TestClient, *, teams: int) -> int:
    """Create a round in a new tournament with these teams and two rooms."""
    response = client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    tournament_id = response.json()["id"]
    for number in range(teams):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {number}", "tournament_id": tournament_id},
        )
    for room in ("Simon 3.40", "Simon 3.41"):
        client.post(
            "/api/v1/rooms",
            json={"name": room, "tournament_id": tournament_id},
        )
    response = client.post(
        "/api/v1/rounds",
        json={
            "name": "Round 1",
            "sequence": 1,
            "tournament_id": tournament_id,
        },
    )
    round_id = response.json()["id"]
    assert isinstance(round_id, int)
    return round_id


def test_draw_has_every_team_in_its_tournament() -> None:
    """Teams in other tournaments are left out."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/teams", json={"name": "Zagreb A", "tournament_id": 2})
        response = client.post(f"/api/v1/rounds/{round_id}/draw")

    [debate] = response.json()
    assert response.status_code == http.HTTPStatus.CREATED
    assert sorted(debate["team_ids"].values()) == [1, 2, 3, 4]


def test_draw_is_saved() -> None:
    """Listing the round's debates returns the ones that were drawn."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        drawn = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        saved = client.get(
            "/api/v1/debates", params={"tournament_id": 1, "round_id": round_id}
        ).json()

    assert saved == drawn


def test_round_with_too_few_teams_is_not_drawn() -> None:
    """A refused draw says why, and leaves the round without debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=5)
        response = client.post(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "/problems/teams-do-not-fill-debates",
        "title": "The available teams do not fill a whole number of debates.",
        "status": 409,
        "team_count": 5,
        "teams_per_debate": 4,
    }
    assert debates == []


def test_drawn_round_cannot_be_deleted() -> None:
    """Deleting a round does not delete a draw that the director may not know about."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        drawn = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        response = client.delete(f"/api/v1/rounds/{round_id}")
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-drawn"
    assert debates == drawn


def test_round_is_drawn_once() -> None:
    """Drawing a round again leaves the first draw as it was."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        first = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        response = client.post(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-drawn"
    assert debates == first


def test_next_round_is_drawn_from_the_results() -> None:
    """A round drawn after another puts the two best teams of each debate together."""
    team_names = [
        "Manchester A",
        "Manchester B",
        "Imperial A",
        "Imperial B",
        "Oxford A",
        "Oxford B",
        "Zagreb A",
        "Zagreb B",
    ]
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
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
        speaker_ids: dict[int, list[int]] = {}
        for team_name in team_names:
            team = client.post(
                "/api/v1/teams",
                json={"name": team_name, "tournament_id": 1},
            ).json()
            speaker_ids[team["id"]] = []
            for speaker_name in ("Alan", "Emmeline"):
                speaker = client.post(
                    "/api/v1/speakers",
                    json={
                        "name": speaker_name,
                        "team_id": team["id"],
                        "institution_id": None,
                    },
                ).json()
                speaker_ids[team["id"]].append(speaker["id"])
        for room in ("Simon 3.40", "Simon 3.41"):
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
        first_round = client.post("/api/v1/rounds/1/draw").json()
        for debate in first_round:
            speeches = {
                position: [
                    {"speaker_id": speaker_id, "points": points[position]}
                    for speaker_id in speaker_ids[team_id]
                ]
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
            )
        second_round = client.post("/api/v1/rounds/2/draw").json()

    winners = sorted(
        debate["team_ids"][position]
        for debate in first_round
        for position in ("opening_government", "opening_opposition")
    )
    assert winners in [sorted(debate["team_ids"].values()) for debate in second_round]


def test_next_round_does_not_wait_for_an_elimination_round() -> None:
    """Preliminary rounds are held before an elimination round, whatever its number."""
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        for team_id in (1, 2, 3, 4):
            client.post(
                "/api/v1/speakers",
                json={"name": "Emmeline", "team_id": team_id, "institution_id": None},
            )
        [debate] = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        client.put(
            f"/api/v1/debates/{debate['id']}/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "ranking": [*points],
                "speeches": {
                    position: [
                        {"speaker_id": team_id, "points": points[position]},
                        {"speaker_id": team_id, "points": points[position]},
                    ]
                    for position, team_id in debate["team_ids"].items()
                },
            },
        ).raise_for_status()
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        response = client.post("/api/v1/rounds/3/draw")

    assert response.status_code == http.HTTPStatus.CREATED


def test_next_round_waits_for_every_result() -> None:
    """A round is not drawn while an earlier round is missing results."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 2",
                "sequence": 2,
                "tournament_id": 1,
            },
        )
        next_round_id = response.json()["id"]
        response = client.post(f"/api/v1/rounds/{next_round_id}/draw")
        debates = client.get(
            "/api/v1/debates", params={"tournament_id": 1, "round_id": next_round_id}
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/earlier-round-unfinished"
    assert debates.json() == []


def test_round_cannot_be_created_before_a_drawn_round() -> None:
    """A round before a drawn round would leave its results out of that draw."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.patch(f"/api/v1/rounds/{round_id}", json={"sequence": 2})
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 1",
                "sequence": 1,
                "tournament_id": 1,
            },
        )
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"
    assert [debate_round["id"] for debate_round in rounds] == [round_id]


def test_draw_in_another_tournament_does_not_stop_a_round() -> None:
    """Rounds can be added to one tournament after a later round of another is drawn."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.patch(f"/api/v1/rounds/{round_id}", json={"sequence": 2})
        client.post(f"/api/v1/rounds/{round_id}/draw")
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        response = client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 2},
        )

    assert response.status_code == http.HTTPStatus.CREATED


def test_drawn_round_keeps_its_place() -> None:
    """A drawn round cannot move, since later draws used its results."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.patch(f"/api/v1/rounds/{round_id}", json={"sequence": 2})
        debate_round = client.get(f"/api/v1/rounds/{round_id}").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-drawn"
    assert debate_round["sequence"] == 1


def test_drawn_round_can_be_renamed() -> None:
    """A patch that leaves a drawn round in its place can change its name."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.patch(
            f"/api/v1/rounds/{round_id}",
            json={"name": "Opening round", "sequence": 1},
        )

    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["name"] == "Opening round"


def test_round_cannot_move_before_a_drawn_round() -> None:
    """A round cannot move before a drawn round, which would not have its results."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.patch(f"/api/v1/rounds/{round_id}", json={"sequence": 2})
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 3",
                "sequence": 3,
                "tournament_id": 1,
            },
        )
        later_round_id = response.json()["id"]
        response = client.patch(
            f"/api/v1/rounds/{later_round_id}",
            json={"sequence": 1},
        )
        later_round = client.get(f"/api/v1/rounds/{later_round_id}").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"
    assert later_round["sequence"] == 3


def test_missing_round_cannot_be_drawn() -> None:
    with http_client() as client:
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Round not found."


def test_deleted_draw_can_be_drawn_again() -> None:
    """Deleting a draw leaves a round that has no debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        deleted = client.delete(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        redrawn = client.post(f"/api/v1/rounds/{round_id}/draw")

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert debates == []
    assert redrawn.status_code == http.HTTPStatus.CREATED


def test_deleting_draw_keeps_other_rounds() -> None:
    """Only the debates in the chosen round are deleted."""
    with http_client() as client:
        _create_round(client, teams=4)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        for name in ("Zagreb A", "Zagreb B", "Zagreb C", "Zagreb D"):
            client.post("/api/v1/teams", json={"name": name, "tournament_id": 2})
        client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 2})
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 1",
                "sequence": 1,
                "tournament_id": 2,
            },
        )
        client.post("/api/v1/rounds/1/draw")
        other_draw = client.post("/api/v1/rounds/2/draw").json()
        client.delete("/api/v1/rounds/1/draw")
        debates = client.get("/api/v1/debates", params={"tournament_id": 2}).json()

    assert debates == other_draw


def test_drawn_team_cannot_be_deleted() -> None:
    """Deleting the team would leave its debate with only three teams."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        debates = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        team_id = debates[0]["team_ids"]["opening_government"]
        response = client.delete(f"/api/v1/teams/{team_id}")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-in-draw"
