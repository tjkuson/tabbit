import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_round(client: TestClient, *, teams: int) -> int:
    """Create a round in a new tournament with the given number of teams."""
    response = client.post(
        "/api/v1/tournaments/create",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    tournament_id = response.json()["id"]
    for number in range(teams):
        client.post(
            "/api/v1/team/create",
            json={"name": f"Team {number}", "tournament_id": tournament_id},
        )
    response = client.post(
        "/api/v1/round/create",
        json={
            "name": "Round 1",
            "sequence": 1,
            "status": "draft",
            "tournament_id": tournament_id,
        },
    )
    round_id = response.json()["id"]
    assert isinstance(round_id, int)
    return round_id


def test_every_team_is_in_one_debate() -> None:
    """The draw puts each team in the tournament in exactly one debate."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        response = client.post(f"/api/v1/round/{round_id}/draw")

    assert response.status_code == http.HTTPStatus.CREATED
    drawn = [
        team_id for debate in response.json() for team_id in debate["team_ids"].values()
    ]
    assert sorted(drawn) == [1, 2, 3, 4, 5, 6, 7, 8]


def test_teams_from_other_tournaments_are_not_drawn() -> None:
    """A tournament's draw ignores the teams in other tournaments."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        response = client.post(
            "/api/v1/team/create",
            json={"name": "Visitors", "tournament_id": response.json()["id"]},
        )
        visitors_id = response.json()["id"]
        response = client.post(f"/api/v1/round/{round_id}/draw")

    assert response.status_code == http.HTTPStatus.CREATED
    assert visitors_id not in response.json()[0]["team_ids"].values()


def test_draw_is_saved() -> None:
    """Listing the round's debates returns the ones that were drawn."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        drawn = client.post(f"/api/v1/round/{round_id}/draw").json()
        saved = client.get("/api/v1/debate/", params={"round_id": round_id}).json()

    assert saved == drawn


def test_round_with_too_few_teams_is_not_drawn() -> None:
    """A refused draw says why, and leaves the round without debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=5)
        response = client.post(f"/api/v1/round/{round_id}/draw")
        debates = client.get("/api/v1/debate/").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "Each debate needs 4 teams, so 5 teams cannot be drawn.",
    }
    assert debates == []


def test_round_is_drawn_once() -> None:
    """Drawing a round again leaves the first draw as it was."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        first = client.post(f"/api/v1/round/{round_id}/draw").json()
        response = client.post(f"/api/v1/round/{round_id}/draw")
        debates = client.get("/api/v1/debate/").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round already has debates."}
    assert debates == first


def test_teams_debate_again_in_the_next_round() -> None:
    """A team can be drawn in more than one round."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        first_draw = client.post(f"/api/v1/round/{round_id}/draw").json()
        first_round = client.get(f"/api/v1/round/{round_id}").json()
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 2",
                "sequence": 2,
                "status": "draft",
                "tournament_id": first_round["tournament_id"],
            },
        )
        next_round_id = response.json()["id"]
        next_draw = client.post(f"/api/v1/round/{next_round_id}/draw").json()

    assert [debate["round_id"] for debate in next_draw] == [next_round_id]
    assert sorted(next_draw[0]["team_ids"].values()) == sorted(
        first_draw[0]["team_ids"].values(),
    )


def test_missing_round_cannot_be_drawn() -> None:
    """Drawing a round that does not exist returns 404."""
    with http_client() as client:
        response = client.post("/api/v1/round/1/draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Round not found."}


def test_deleted_draw_can_be_drawn_again() -> None:
    """Deleting a draw leaves a round that has no debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        client.post(f"/api/v1/round/{round_id}/draw")
        deleted = client.delete(f"/api/v1/round/{round_id}/draw")
        debates = client.get("/api/v1/debate/").json()
        redrawn = client.post(f"/api/v1/round/{round_id}/draw")

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert debates == []
    assert redrawn.status_code == http.HTTPStatus.CREATED


def test_deleting_draw_keeps_other_rounds() -> None:
    """Only the debates in the chosen round are deleted."""
    with http_client() as client:
        _create_round(client, teams=4)
        client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 2",
                "sequence": 2,
                "status": "draft",
                "tournament_id": 1,
            },
        )
        client.post("/api/v1/round/1/draw")
        second_draw = client.post("/api/v1/round/2/draw").json()
        client.delete("/api/v1/round/1/draw")
        debates = client.get("/api/v1/debate/").json()

    assert debates == second_draw


def test_missing_round_has_no_draw_to_delete() -> None:
    """Deleting the draw of a round that does not exist returns 404."""
    with http_client() as client:
        response = client.delete("/api/v1/round/1/draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Round not found."}


def test_drawn_team_cannot_be_deleted() -> None:
    """Deleting the team would leave its debate with only three teams."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        debates = client.post(f"/api/v1/round/{round_id}/draw").json()
        team_id = debates[0]["team_ids"]["opening_government"]
        response = client.delete(f"/api/v1/team/{team_id}")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_deleting_tournament_deletes_its_draws() -> None:
    """A draw does not stop its tournament from being deleted."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/round/{round_id}/draw")
        tournament_id = client.get("/api/v1/tournaments/").json()[0]["id"]
        response = client.delete(f"/api/v1/tournaments/{tournament_id}")
        debates = client.get("/api/v1/debate/").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debates == []
