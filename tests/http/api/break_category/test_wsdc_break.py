from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *kinds: str) -> None:
    """Add teams of these kinds, and a category of them all where three teams break."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Schools",
            "slug": "schools",
            "regulations": {"format": "wsdc"},
        },
    )
    for team_id, kind in enumerate(kinds, start=1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1, "kind": kind},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 3,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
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


def test_first_seed_waits_for_the_winner_of_the_other_two() -> None:
    """Three teams break, so only two of them are in the semi-final."""
    with http_client() as client:
        _add_teams(client, "competing", "competing", "competing")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [3, 1, 2], "ties": [[3, 1, 2]]},
        )
        _add_elimination_round(client, "Semi-final", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1, 2]})
        [semi_final] = client.post("/api/v1/rounds/1/draw").json()
        client.put(
            "/api/v1/debates/1/result",
            json={"type": "wsdc_walkover", "revision": 0, "absent_team_ids": [1]},
        ).raise_for_status()
        [final] = client.post("/api/v1/rounds/2/draw").json()

    assert semi_final["team_ids"] == {"higher_place": 1, "lower_place": 2}
    assert final["team_ids"] == {"higher_place": 3, "lower_place": 2}


def test_swing_team_is_not_eligible_for_a_break() -> None:
    """It only makes up the numbers, even in a category for every team."""
    with http_client() as client:
        _add_teams(client, "competing", "swing", "competing")
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert [entry["standing"]["team_id"] for entry in eligible] == [1, 3]


def test_only_the_final_of_each_break_category_is_prepared() -> None:
    """The open final is prepared too, although the novice one is held after it."""
    with http_client() as client:
        _add_teams(client, "competing", "competing", "competing")
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": 1,
                "sequence": 2,
                "size": 2,
                "multiple_breaks": "allowed",
                "eligibility": {"type": "every_team"},
            },
        ).raise_for_status()
        _add_elimination_round(client, "Semi-final", sequence=1)
        _add_elimination_round(client, "Final", sequence=2)
        _add_elimination_round(client, "Novice final", sequence=3)
        client.patch("/api/v1/break-categories/1", json={"round_ids": [1, 2]})
        client.patch("/api/v1/break-categories/2", json={"round_ids": [3]})
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert [(round_["name"], round_["preparation"]) for round_ in rounds] == [
        ("Semi-final", "impromptu"),
        ("Final", "prepared"),
        ("Novice final", "prepared"),
    ]
