from tabbit.testing import http_client


def test_rounds_are_listed_in_sequence() -> None:
    """Rounds do not have to be created in the order that they are debated."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for sequence in (2, 1):
            client.post(
                "/api/v1/round/create",
                json={
                    "name": f"Round {sequence}",
                    "sequence": sequence,
                    "status": "draft",
                    "tournament_id": 1,
                },
            )
        rounds = client.get("/api/v1/round/", params={"tournament_id": 1}).json()

    assert [debate_round["name"] for debate_round in rounds] == ["Round 1", "Round 2"]
