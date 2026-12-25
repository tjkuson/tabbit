import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, teams: int) -> None:
    """Add a tournament with two rooms and no rounds, so that its teams are level."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
    for room in ("Room 3.204", "Room 4.209"):
        client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})


def _add_category(
    client: TestClient,
    name: str,
    *,
    sequence: int,
    size: int,
    multiple_breaks: str,
) -> None:
    """Add a category that every team can break in."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": name,
            "tournament_id": 1,
            "sequence": sequence,
            "size": size,
            "multiple_breaks": multiple_breaks,
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def _make_break(client: TestClient, *, category_id: int, team_ids: list[int]) -> None:
    client.put(
        f"/api/v1/break-categories/{category_id}/break",
        json={"team_ids": team_ids},
    ).raise_for_status()


def _add_elimination_round(client: TestClient, name: str, *, sequence: int) -> None:
    client.post(
        "/api/v1/rounds",
        json={
            "name": name,
            "sequence": sequence,
            "tournament_id": 1,
            "kind": "elimination",
        },
    ).raise_for_status()


def _save_advancing(client: TestClient, *, debate_id: int, team_ids: list[int]) -> None:
    """Save a ballot that names these teams as advancing from a debate."""
    drawn = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
    advancing = [position for position, team_id in drawn.items() if team_id in team_ids]
    client.put(
        f"/api/v1/debates/{debate_id}/ballot",
        json={"type": "elimination", "revision": 0, "advancing": advancing},
    ).raise_for_status()


def test_first_round_of_a_break_has_the_best_seed_meet_the_worst() -> None:
    """A break of eight has seeds 1, 4, 5, and 8 in one semi-final."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[2, 1, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CREATED
    assert [
        (debate["number"], sorted(debate["team_ids"].values()))
        for debate in response.json()
    ] == [(1, [2, 4, 5, 8]), (2, [1, 3, 6, 7])]
    assert [debate["advancing_count"] for debate in response.json()] == [2, 2]


def test_next_round_of_a_break_has_the_teams_that_advanced() -> None:
    """The final is one debate, which one team wins."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        client.post("/api/v1/rounds/1/draw")
        _save_advancing(client, debate_id=1, team_ids=[4, 8])
        _save_advancing(client, debate_id=2, team_ids=[2, 3])
        [final] = client.post("/api/v1/rounds/2/draw").json()

    assert sorted(final["team_ids"].values()) == [2, 3, 4, 8]
    assert final["advancing_count"] == 1


def test_partial_break_has_the_best_seeds_join_the_advancing_from_its_first_round() -> (
    None
):
    """In a break of six, seeds 3 to 6 debate for two places beside seeds 1 and 2."""
    with http_client() as client:
        _add_teams(client, teams=6)
        _add_category(client, "Open", sequence=1, size=6, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6])
        _add_elimination_round(client, "Partial semi-final", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        [partial] = client.post("/api/v1/rounds/1/draw").json()
        _save_advancing(client, debate_id=1, team_ids=[4, 5])
        [final] = client.post("/api/v1/rounds/2/draw").json()

    assert sorted(partial["team_ids"].values()) == [3, 4, 5, 6]
    assert sorted(final["team_ids"].values()) == [1, 2, 4, 5]


def test_category_needs_a_round_for_each_round_of_its_break() -> None:
    """A break of eight has semi-finals and a final, so one round is not enough."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-round-not-ready"
    assert response.json()["not_ready"] == [
        {"type": "not_ready", "break_category_id": 1, "reason": "wrong_round_count"},
    ]


def test_round_waits_for_the_break_of_each_of_its_categories() -> None:
    """The refusal names the category that is not ready, and not the one that is."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, size=4, multiple_breaks="forbidden")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1]})
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["not_ready"] == [
        {"type": "not_ready", "break_category_id": 2, "reason": "break_not_made"},
    ]


def test_round_says_what_each_of_its_categories_would_debate() -> None:
    """What drawing a round would do can be read without trying to draw it."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[4, 3, 2, 1])
        _add_elimination_round(client, "Finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1]})
        response = client.get("/api/v1/rounds/1/break-categories")

    assert response.json() == [
        {
            "type": "ready",
            "break_category_id": 1,
            "team_ids": [[4, 3, 2, 1]],
            "advancing_per_debate": 1,
        },
        {"type": "not_ready", "break_category_id": 2, "reason": "break_not_made"},
    ]


def test_drawn_round_has_the_debates_of_each_of_its_categories() -> None:
    """Its draw stands, so it is not planned again from who can break now."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw")
        client.put("/api/v1/break-categories/1/excluded-teams/4")
        response = client.get("/api/v1/rounds/1/break-categories")

    assert response.json() == [
        {"type": "drawn", "break_category_id": 1, "debate_ids": [1]},
    ]


def test_missing_round_has_no_break_categories() -> None:
    """A round that does not exist is not reported as one without categories."""
    with http_client() as client:
        response = client.get("/api/v1/rounds/1/break-categories")

    assert response.json()["detail"] == "Round not found."
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_round_waits_for_every_ballot_of_the_round_before() -> None:
    """Until both semi-finals are decided, nobody knows who is in the final."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        client.post("/api/v1/rounds/1/draw")
        _save_advancing(client, debate_id=1, team_ids=[4, 8])
        response = client.post("/api/v1/rounds/2/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["not_ready"] == [
        {
            "type": "not_ready",
            "break_category_id": 1,
            "reason": "previous_round_unfinished",
        },
    ]


def test_categories_take_the_first_rooms_in_order_of_sequence() -> None:
    """Rooms follow the sequence of the categories, and not when each was added."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "ESL", sequence=2, size=4, multiple_breaks="forbidden")
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=2, team_ids=[1, 2, 3, 4])
        _make_break(client, category_id=1, team_ids=[5, 6, 7, 8])
        _add_elimination_round(client, "Finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1]})
        debates = client.post("/api/v1/rounds/1/draw").json()

    assert [
        (debate["room_id"], sorted(debate["team_ids"].values())) for debate in debates
    ] == [(1, [1, 2, 3, 4]), (2, [5, 6, 7, 8])]


def test_debates_are_listed_by_break_category() -> None:
    """Filtering by category leaves out the other debates of a round that it shares."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, size=4, multiple_breaks="forbidden")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _make_break(client, category_id=2, team_ids=[5, 6, 7, 8])
        _add_elimination_round(client, "Finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw")
        response = client.get("/api/v1/debates", params={"break_category_id": 2})

    [final] = response.json()
    assert final["type"] == "elimination"
    assert final["break_category_id"] == 2
    assert sorted(final["team_ids"].values()) == [5, 6, 7, 8]


def test_team_cannot_debate_for_two_categories_in_the_same_round() -> None:
    """A team that breaks twice needs the two breaks to be held at different times."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _add_category(client, "Novice", sequence=2, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _make_break(client, category_id=2, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Finals", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1]})
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-in-multiple-debates"
    assert response.json()["team_ids"] == [1, 2, 3, 4]


def test_elimination_round_without_a_category_cannot_be_drawn() -> None:
    """A team reaches an elimination round through a category that has the round."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_elimination_round(client, "Final", sequence=1)
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-without-break-category"


def test_elimination_round_needs_a_room_for_each_debate() -> None:
    """The refusal says how many more rooms the round needs."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        client.put("/api/v1/rounds/1/rooms/2", json={"is_available": False})
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-shortage"
    assert response.json()["missing_rooms"] == 1


def test_no_team_is_in_an_elimination_round_until_it_is_drawn() -> None:
    """Then only the teams in its debates are, and not a team that did not break."""
    with http_client() as client:
        _add_teams(client, teams=5)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        before = client.get("/api/v1/rounds/1/teams").json()
        client.post("/api/v1/rounds/1/draw")
        after = client.get("/api/v1/rounds/1/teams").json()

    assert [team["team_id"] for team in before if team["is_available"]] == []
    assert [team["team_id"] for team in after if team["is_available"]] == [1, 2, 3, 4]


def test_team_cannot_be_made_available_for_an_elimination_round() -> None:
    """A team is in one by breaking or advancing, not by being ticked."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_elimination_round(client, "Final", sequence=1)
        response = client.put("/api/v1/rounds/1/teams/1", json={"is_available": True})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/elimination-round"


def test_later_round_of_a_break_cannot_be_deleted_once_its_first_is_drawn() -> None:
    """The break would be left without a round for its final."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, size=8, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6, 7, 8])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.delete("/api/v1/rounds/2")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-in-drawn-break"


def test_elimination_round_waits_for_every_preliminary_round() -> None:
    """A preliminary round that is added after the break is made is held first."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        ).raise_for_status()
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/preliminary-round-unfinished"


def test_preliminary_round_cannot_be_added_once_an_elimination_round_is_drawn() -> None:
    """The break was made from the standings of the preliminary rounds there were."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        response = client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/later-round-drawn"


def test_tournament_with_a_drawn_break_can_be_deleted() -> None:
    """Its categories, breaks, advancing teams, and judge break go with it."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        _save_advancing(client, debate_id=1, team_ids=[1])
        client.post("/api/v1/tags", json={"name": "Novice", "tournament_id": 1})
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": 1,
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligibility": {
                    "type": "tag_rule",
                    "speakers": "every",
                    "tag_ids": [1],
                },
            },
        ).raise_for_status()
        client.put("/api/v1/break-categories/2/excluded-teams/1").raise_for_status()
        client.post(
            "/api/v1/judges",
            json={
                "name": "Marie Stopes",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.put(
            "/api/v1/tournaments/1/judge-break",
            json={"judge_ids": [1]},
        ).raise_for_status()
        response = client.delete("/api/v1/tournaments/1")
        categories = client.get("/api/v1/break-categories").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert categories == []


def test_later_round_of_a_drawn_break_can_move_to_another_round() -> None:
    """Two breaks whose best teams are the same cannot share a final after all."""
    with http_client() as client:
        _add_teams(client, teams=10)
        _add_category(client, "Open", sequence=1, size=6, multiple_breaks="allowed")
        _add_category(client, "Novice", sequence=2, size=6, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4, 5, 6])
        _make_break(client, category_id=2, team_ids=[1, 2, 7, 8, 9, 10])
        _add_elimination_round(client, "Semi-finals", sequence=1)
        _add_elimination_round(client, "Finals", sequence=2)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1, 2]})
        client.put("/api/v1/break-categories/2/rounds", json={"round_ids": [1, 2]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        _save_advancing(client, debate_id=1, team_ids=[3, 4])
        _save_advancing(client, debate_id=2, team_ids=[7, 8])
        shared = client.post("/api/v1/rounds/2/draw")
        _add_elimination_round(client, "Novice final", sequence=3)
        moved = client.put(
            "/api/v1/break-categories/2/rounds",
            json={"round_ids": [1, 3]},
        )
        [open_final] = client.post("/api/v1/rounds/2/draw").json()
        [novice_final] = client.post("/api/v1/rounds/3/draw").json()

    assert shared.json()["type"] == "/problems/team-in-multiple-debates"
    assert moved.status_code == http.HTTPStatus.NO_CONTENT
    assert sorted(open_final["team_ids"].values()) == [1, 2, 3, 4]
    assert sorted(novice_final["team_ids"].values()) == [1, 2, 7, 8]


def test_first_round_waits_while_a_team_of_the_break_cannot_break() -> None:
    """A team that is excluded after the break is made is not drawn all the same."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, size=4, multiple_breaks="allowed")
        _make_break(client, category_id=1, team_ids=[1, 2, 3, 4])
        _add_elimination_round(client, "Final", sequence=1)
        client.put("/api/v1/break-categories/1/rounds", json={"round_ids": [1]})
        client.put("/api/v1/break-categories/1/excluded-teams/4")
        response = client.post("/api/v1/rounds/1/draw")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["not_ready"] == [
        {"type": "not_ready", "break_category_id": 1, "reason": "team_cannot_break"},
    ]
