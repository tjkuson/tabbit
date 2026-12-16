import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _create_round(client: TestClient, *, teams: int) -> int:
    """Create a round in a new tournament with these teams and two rooms."""
    response = client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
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


def test_every_team_is_in_one_debate() -> None:
    """The draw puts each team in the tournament in exactly one debate."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        response = client.post(f"/api/v1/rounds/{round_id}/draw")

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
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        response = client.post(
            "/api/v1/teams",
            json={"name": "Visitors", "tournament_id": response.json()["id"]},
        )
        visitors_id = response.json()["id"]
        response = client.post(f"/api/v1/rounds/{round_id}/draw")

    assert response.status_code == http.HTTPStatus.CREATED
    assert visitors_id not in response.json()[0]["team_ids"].values()


def test_draw_is_saved() -> None:
    """Listing the round's debates returns the ones that were drawn."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        drawn = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        saved = client.get("/api/v1/debates", params={"round_id": round_id}).json()

    assert saved == drawn


def test_round_with_too_few_teams_is_not_drawn() -> None:
    """A refused draw says why, and leaves the round without debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=5)
        response = client.post(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "Each debate needs 4 teams, so 5 teams cannot be drawn.",
    }
    assert debates == []


def test_drawn_round_cannot_be_deleted() -> None:
    """Deleting a round does not delete a draw that the user may not know about."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        drawn = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        response = client.delete(f"/api/v1/rounds/{round_id}")
        debates = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round already has debates."}
    assert debates == drawn


def test_round_is_drawn_once() -> None:
    """Drawing a round again leaves the first draw as it was."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        first = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        response = client.post(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round already has debates."}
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
            json={"name": "Manchester IV", "slug": "manchesteriv"},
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
                    json={"name": speaker_name, "team_id": team["id"]},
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
                f"/api/v1/debates/{debate['id']}/ballot",
                json={"revision": 0, "speeches": speeches},
            )
        second_round = client.post("/api/v1/rounds/2/draw").json()

    winners = sorted(
        debate["team_ids"][position]
        for debate in first_round
        for position in ("opening_government", "opening_opposition")
    )
    assert winners in [sorted(debate["team_ids"].values()) for debate in second_round]


def test_next_round_waits_for_every_ballot() -> None:
    """A round is not drawn while an earlier round is missing ballots."""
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
        debates = client.get("/api/v1/debates", params={"round_id": next_round_id})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "Every earlier round needs a draw and all of its ballots.",
    }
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
        rounds = client.get("/api/v1/rounds").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A later round already has debates."}
    assert [debate_round["id"] for debate_round in rounds] == [round_id]


def test_drawn_round_keeps_its_place() -> None:
    """A drawn round cannot move, since later draws used its results."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        response = client.patch(f"/api/v1/rounds/{round_id}", json={"sequence": 2})
        debate_round = client.get(f"/api/v1/rounds/{round_id}").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round already has debates."}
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
    assert response.json() == {"detail": "A later round already has debates."}
    assert later_round["sequence"] == 3


def test_missing_round_cannot_be_drawn() -> None:
    """Drawing a round that does not exist returns 404."""
    with http_client() as client:
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Round not found."}


def test_deleted_draw_can_be_drawn_again() -> None:
    """Deleting a draw leaves a round that has no debates."""
    with http_client() as client:
        round_id = _create_round(client, teams=8)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        deleted = client.delete(f"/api/v1/rounds/{round_id}/draw")
        debates = client.get("/api/v1/debates").json()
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
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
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
        debates = client.get("/api/v1/debates").json()

    assert debates == other_draw


def test_missing_round_has_no_draw_to_delete() -> None:
    """Deleting the draw of a round that does not exist returns 404."""
    with http_client() as client:
        response = client.delete("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Round not found."}


def test_drawn_team_cannot_be_deleted() -> None:
    """Deleting the team would leave its debate with only three teams."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        debates = client.post(f"/api/v1/rounds/{round_id}/draw").json()
        team_id = debates[0]["team_ids"]["opening_government"]
        response = client.delete(f"/api/v1/teams/{team_id}")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_deleting_tournament_deletes_its_draws() -> None:
    """A draw does not stop its tournament from being deleted."""
    with http_client() as client:
        round_id = _create_round(client, teams=4)
        client.post(f"/api/v1/rounds/{round_id}/draw")
        tournament_id = client.get("/api/v1/tournaments").json()[0]["id"]
        response = client.delete(f"/api/v1/tournaments/{tournament_id}")
        debates = client.get("/api/v1/debates").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert debates == []
