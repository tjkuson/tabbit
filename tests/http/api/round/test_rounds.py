import http

from tabbit.testing import http_client


def test_rounds_start_from_one() -> None:
    """A round cannot come before the first one."""
    with http_client() as client:
        response = client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 0",
                "sequence": 0,
                "tournament_id": 1,
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "sequence"]


def test_rounds_are_listed_in_sequence() -> None:
    """Rounds do not have to be created in the order that they are debated."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        for sequence in (2, 1):
            client.post(
                "/api/v1/rounds",
                json={
                    "name": f"Round {sequence}",
                    "sequence": sequence,
                    "tournament_id": 1,
                },
            )
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert [debate_round["name"] for debate_round in rounds] == ["Round 1", "Round 2"]


def test_deleting_a_round_deletes_its_motions() -> None:
    """A motion does not stop its round from being deleted, and goes with it."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        client.post(
            "/api/v1/motions",
            json={"text": "This house would abolish the monarchy", "round_id": 1},
        )
        response = client.delete("/api/v1/rounds/1")
        motions = client.get("/api/v1/motions", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert motions == []


def test_preliminary_rounds_are_listed_before_elimination_rounds() -> None:
    """Each kind has its own sequence, so a preliminary round can be added later."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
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
        response = client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert [debate_round["name"] for debate_round in rounds] == ["Round 1", "Final"]
