import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(
    client: TestClient,
    *seeding_groups: str,
    rounds: int = 3,
    rooms: int = 2,
) -> None:
    """Add a team in each of these seeding groups to a new tournament."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Schools",
            "slug": "schools",
            "regulations": {"format": "wsdc"},
        },
    )
    for number, seeding_group in enumerate(seeding_groups, start=1):
        client.post(
            "/api/v1/teams",
            json={
                "name": f"Manchester {number}",
                "tournament_id": 1,
                "seeding_group": seeding_group,
            },
        ).raise_for_status()
    for sequence in range(1, rounds + 1):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )
    for floor in range(1, rooms + 1):
        client.post(
            "/api/v1/rooms",
            json={"name": f"Room {floor}.204", "tournament_id": 1},
        )


def test_every_round_is_drawn_at_once() -> None:
    """Four teams have two debates in each of the three rounds."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        response = client.post("/api/v1/tournaments/1/preliminary-draw")
        saved = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert response.json() == saved
    assert [debate["round_id"] for debate in saved] == [1, 1, 2, 2, 3, 3]


def test_every_team_has_each_side_once_in_the_prepared_rounds() -> None:
    """Rounds 1 and 2 are prepared, and rounds 3 and 4 are impromptu."""
    with http_client() as client:
        _add_teams(client, *["unseeded"] * 10, rounds=4, rooms=5)
        debates = client.post("/api/v1/tournaments/1/preliminary-draw").json()

    first_propositions = {
        debate["team_ids"]["proposition"]
        for debate in debates
        if debate["round_id"] == 1
    }
    second_propositions = {
        debate["team_ids"]["proposition"]
        for debate in debates
        if debate["round_id"] == 2
    }
    assert first_propositions.isdisjoint(second_propositions)


@pytest.mark.parametrize(
    ("seeding_groups", "rounds", "refusal"),
    [
        pytest.param(
            ["a", "b"],
            0,
            {"type": "/problems/no-preliminary-rounds"},
            id="no rounds",
        ),
        pytest.param(
            ["a", "b"],
            3,
            {"type": "/problems/too-many-rounds", "most": 1},
            id="too many rounds",
        ),
        pytest.param(
            ["a", "a", "b", "b", "c"],
            3,
            {
                "type": "/problems/teams-do-not-fill-debates",
                "team_count": 5,
                "teams_per_debate": 2,
            },
            id="odd number of teams",
        ),
        pytest.param(
            ["a", "b", "c", "unseeded"],
            3,
            {"type": "/problems/teams-unseeded", "team_ids": [4]},
            id="one team unseeded",
        ),
        pytest.param(
            ["a", "a", "b", "b", "c", "c"],
            3,
            {"type": "/problems/room-shortage", "missing_rooms": 1},
            id="too few rooms",
        ),
    ],
)
def test_refusal_says_what_keeps_the_rounds_from_being_drawn(
    seeding_groups: list[str],
    rounds: int,
    refusal: dict[str, object],
) -> None:
    """There are two rooms."""
    with http_client() as client:
        _add_teams(client, *seeding_groups, rounds=rounds, rooms=2)
        response = client.post("/api/v1/tournaments/1/preliminary-draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json().items() >= refusal.items()


def test_teams_have_to_be_there_for_every_round() -> None:
    """Team 4 misses the second round, so nobody can meet it in that one."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"teams": [{"team_id": 4, "is_available": False}]},
        )
        response = client.post("/api/v1/tournaments/1/preliminary-draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/teams-change-between-rounds"
    assert response.json()["team_ids"] == [4]


def test_swing_team_does_not_count_towards_the_size_of_a_tournament() -> None:
    """With 24 competing teams, each round would be drawn on its own."""
    with http_client() as client:
        _add_teams(client, *["unseeded"] * 23, rounds=1, rooms=12)
        client.post(
            "/api/v1/teams",
            json={"name": "Zagreb", "tournament_id": 1, "kind": "swing"},
        )
        response = client.post("/api/v1/tournaments/1/preliminary-draw")

    assert response.status_code == http.HTTPStatus.CREATED


def test_tournament_is_as_large_as_it_was_when_it_started() -> None:
    """By rule 6.4(e), a withdrawal gives a 3-0 win, though only 23 teams are left."""
    with http_client() as client:
        _add_teams(client, *["unseeded"] * 24, rounds=1, rooms=12)
        [debate, *_] = client.post("/api/v1/rounds/1/draw").json()
        client.put(
            f"/api/v1/teams/{debate['team_ids']['proposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        [best, *_] = client.get("/api/v1/tournaments/1/team-standings").json()

    assert best["team_id"] == debate["team_ids"]["opposition"]
    assert best["scores"][:2] == [
        {"measure": "wins", "value": 1},
        {"measure": "ballots", "value": 3},
    ]


def test_small_tournament_does_not_draw_a_round_on_its_own() -> None:
    """By rules 6.1 and 6.2, fewer than 24 teams have every round drawn in advance."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/drawn-in-advance"


def test_tournaments_are_listed_with_how_each_draws_its_rounds() -> None:
    """The first has 24 teams, and the second has none yet."""
    with http_client() as client:
        _add_teams(client, *["unseeded"] * 24)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Schools",
                "slug": "zagreb",
                "regulations": {"format": "wsdc"},
            },
        ).raise_for_status()
        listed = client.get("/api/v1/tournaments").json()

    assert [tournament["draw_schedule"] for tournament in listed] == [
        "round_by_round",
        "in_advance",
    ]


def test_rounds_that_were_drawn_together_stay_together() -> None:
    """None can be drawn again, deleted on its own, or added to the others."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        client.post("/api/v1/tournaments/1/preliminary-draw").raise_for_status()
        drawn_again = client.post("/api/v1/tournaments/1/preliminary-draw")
        deleted = client.delete("/api/v1/rounds/3/draw")
        added = client.post(
            "/api/v1/rounds",
            json={"name": "Round 4", "sequence": 4, "tournament_id": 1},
        )

    assert drawn_again.status_code == http.HTTPStatus.CONFLICT
    assert drawn_again.json()["type"] == "/problems/round-drawn"
    assert deleted.status_code == http.HTTPStatus.CONFLICT
    assert deleted.json()["type"] == "/problems/drawn-in-advance"
    assert added.status_code == http.HTTPStatus.CONFLICT
    assert added.json()["type"] == "/problems/drawn-in-advance"


def test_draw_is_deleted_as_a_whole() -> None:
    """No round keeps its debates, so all of them can be drawn again."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        client.post("/api/v1/tournaments/1/preliminary-draw").raise_for_status()
        response = client.delete("/api/v1/tournaments/1/preliminary-draw")
        left = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert left == []


@pytest.mark.parametrize(
    "draw",
    [
        pytest.param("/api/v1/rounds/1/draw", id="one round"),
        pytest.param("/api/v1/tournaments/1/preliminary-draw", id="every round"),
    ],
)
def test_draw_that_was_not_made_cannot_be_deleted(draw: str) -> None:
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        response = client.delete(draw)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Draw not found."


def test_draw_is_kept_once_it_has_a_judge_or_a_result() -> None:
    """Either would be lost with it."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d")
        [debate, *_] = client.post("/api/v1/tournaments/1/preliminary-draw").json()
        client.post(
            "/api/v1/judges",
            json={
                "name": "Dorothy",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                    },
                ],
            },
        ).raise_for_status()
        with_judge = client.delete("/api/v1/tournaments/1/preliminary-draw")
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "wsdc_walkover",
                "revision": 0,
                "absent_team_ids": [debate["team_ids"]["opposition"]],
            },
        ).raise_for_status()
        with_result = client.delete("/api/v1/tournaments/1/preliminary-draw")

    assert with_judge.status_code == http.HTTPStatus.CONFLICT
    assert with_judge.json()["type"] == "/problems/round-has-judges"
    assert with_result.status_code == http.HTTPStatus.CONFLICT
    assert with_result.json()["type"] == "/problems/round-has-results"


def test_draw_is_kept_once_a_final_is_drawn() -> None:
    """A team left each debate, so there are no results that would keep it."""
    with http_client() as client:
        _add_teams(client, "a", "b", "c", "d", rounds=1)
        debates = client.post("/api/v1/tournaments/1/preliminary-draw").json()
        for debate in debates:
            client.put(
                f"/api/v1/teams/{debate['team_ids']['opposition']}/withdrawal",
                json={"round_id": 1},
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
            },
        )
        finalists = [debate["team_ids"]["proposition"] for debate in debates]
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": finalists, "ties": [finalists]},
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
        client.patch("/api/v1/break-categories/1", json={"round_ids": [2]})
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        response = client.delete("/api/v1/tournaments/1/preliminary-draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"


@pytest.mark.parametrize(
    "method",
    [
        pytest.param(http.HTTPMethod.POST, id="create"),
        pytest.param(http.HTTPMethod.DELETE, id="delete"),
    ],
)
def test_missing_tournament_has_no_preliminary_draw(method: http.HTTPMethod) -> None:
    """Nothing has been added, so there is no tournament 1."""
    with http_client() as client:
        response = client.request(method, "/api/v1/tournaments/1/preliminary-draw")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Tournament not found."
