import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, teams: int, rounds: int) -> None:
    """Add teams to a new tournament that draws round by round."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester Schools", "slug": "schools", "format": "wsdc"},
    )
    client.patch(
        "/api/v1/tournaments/1",
        json={
            "draw_method": "round_by_round",
            "ballot_count": "every_ballot",
        },
    ).raise_for_status()
    for number in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {number}", "tournament_id": 1},
        )
    for number in range(1, teams // 2 + 1):
        client.post(
            "/api/v1/rooms",
            json={"name": f"Room {number}.204", "tournament_id": 1},
        )
    for sequence in range(1, rounds + 1):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )


def test_teams_never_meet_twice() -> None:
    """With eight teams, four rounds can always be drawn without a rematch."""
    pairs = []
    with http_client() as client:
        _add_teams(client, teams=8, rounds=4)
        for round_id in (1, 2, 3, 4):
            debates = client.post(f"/api/v1/rounds/{round_id}/draw").json()
            for debate in debates:
                pairs.append(frozenset(debate["team_ids"].values()))
                client.put(
                    f"/api/v1/debates/{debate['id']}/result",
                    json={
                        "type": "wsdc_walkover",
                        "revision": 0,
                        "absent_team_ids": [debate["team_ids"]["opposition"]],
                    },
                ).raise_for_status()

    assert len(pairs) == 16
    assert len(set(pairs)) == 16


def test_tournament_that_draws_round_by_round_has_no_draw_in_advance() -> None:
    """Drawing or deleting every round at once is for tournaments that choose it."""
    with http_client() as client:
        _add_teams(client, teams=2, rounds=1)
        created = client.post("/api/v1/tournaments/1/preliminary-draw")
        deleted = client.delete("/api/v1/tournaments/1/preliminary-draw")

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == "/problems/no-draw-in-advance"
    assert deleted.status_code == http.HTTPStatus.CONFLICT
    assert deleted.json()["type"] == "/problems/no-draw-in-advance"


def test_way_that_rounds_are_drawn_cannot_change_once_one_is() -> None:
    """The rest could be drawn neither alone nor together."""
    with http_client() as client:
        _add_teams(client, teams=4, rounds=2)
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.patch(
            "/api/v1/tournaments/1",
            json={
                "draw_method": "in_advance",
                "ballot_count": "every_ballot",
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/draw-method-in-use"


def test_draw_cannot_be_deleted_once_a_later_round_is_drawn() -> None:
    """The second round is drawn from the first, which does not need results yet."""
    with http_client() as client:
        _add_teams(client, teams=4, rounds=2)
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        response = client.delete("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"


def test_seeded_round_needs_every_team_seeded_or_none() -> None:
    """Only team 1 is in a seeding group, so nobody knows who team 2 should meet."""
    with http_client() as client:
        _add_teams(client, teams=2, rounds=1)
        client.patch("/api/v1/teams/1", json={"seeding_group": "a"}).raise_for_status()
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/teams-unseeded"
    assert response.json()["team_ids"] == [2]


def test_proposed_panel_has_an_odd_number_of_judges() -> None:
    """Four judges are free, so the weakest of them is left out."""
    with http_client() as client:
        _add_teams(client, teams=2, rounds=1)
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        for judge, score in (("Dorothy", 9), ("Marie", 8), ("Niels", 7), ("Ada", 6)):
            client.post(
                "/api/v1/judges",
                json={
                    "name": judge,
                    "tournament_id": 1,
                    "institution_id": None,
                    "highest_role": "chair",
                    "base_score": score,
                },
            )
        proposal = client.get("/api/v1/rounds/1/draw/judges/proposal").json()

    assert [move["judge_id"] for move in proposal["moves"]] == [1, 2, 3]


def test_break_that_the_standings_have_overtaken_is_drawn_only_if_it_stands() -> None:
    """The wrong team was recorded as absent, so the other one was the best."""
    with http_client() as client:
        _add_teams(client, teams=2, rounds=1)
        [debate] = client.post("/api/v1/rounds/1/draw").json()
        winner = debate["team_ids"]["proposition"]
        loser = debate["team_ids"]["opposition"]
        client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [loser]},
        ).raise_for_status()
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        ).raise_for_status()
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Open",
                "tournament_id": 1,
                "sequence": 1,
                "size": 2,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
                "round_ids": [2],
            },
        ).raise_for_status()
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [winner, loser]},
        ).raise_for_status()
        client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 1, "absent_team_ids": [winner]},
        ).raise_for_status()
        refused = client.post("/api/v1/rounds/2/draw")
        other_break = client.post(
            "/api/v1/rounds/2/draw",
            json={
                "kept_breaks": [{"break_category_id": 1, "team_ids": [loser, winner]}]
            },
        )
        [final] = client.post(
            "/api/v1/rounds/2/draw",
            json={
                "kept_breaks": [{"break_category_id": 1, "team_ids": [winner, loser]}],
            },
        ).json()

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/breaks-out-of-date"
    assert refused.json()["break_category_ids"] == [1]
    assert other_break.status_code == http.HTTPStatus.CONFLICT
    assert final["team_ids"] == {"higher_place": winner, "lower_place": loser}
