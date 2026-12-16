from tabbit.testing import http_client


def test_tags_in_a_tournament_are_in_the_order_they_were_created() -> None:
    """Filtering the tags by tournament does not change their order."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/tags", json={"name": "Novice", "tournament_id": 1})
        client.post("/api/v1/tags", json={"name": "ESL", "tournament_id": 1})
        tags = client.get("/api/v1/tags", params={"tournament_id": 1}).json()

    assert [tag["name"] for tag in tags] == ["Novice", "ESL"]


def test_tagged_speakers_are_in_the_order_they_were_created() -> None:
    """The order in which speakers were tagged does not matter."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/teams",
            json={"name": "Manchester A", "tournament_id": 1},
        )
        client.post("/api/v1/speakers", json={"name": "Alan", "team_id": 1})
        client.post("/api/v1/speakers", json={"name": "Emmeline", "team_id": 1})
        client.post("/api/v1/tags", json={"name": "Novice", "tournament_id": 1})
        client.post("/api/v1/tags/1/speakers", json={"speaker_ids": [2]})
        client.post("/api/v1/tags/1/speakers", json={"speaker_ids": [1]})
        speakers = client.get("/api/v1/tags/1/speakers").json()

    assert [speaker["name"] for speaker in speakers] == ["Alan", "Emmeline"]


def test_tagged_judges_are_in_the_order_they_were_created() -> None:
    """The order in which judges were tagged does not matter."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/judges", json={"name": "Alan", "tournament_id": 1})
        client.post(
            "/api/v1/judges",
            json={"name": "Emmeline", "tournament_id": 1},
        )
        client.post("/api/v1/tags", json={"name": "Expert", "tournament_id": 1})
        client.post("/api/v1/tags/1/judges", json={"judge_ids": [2]})
        client.post("/api/v1/tags/1/judges", json={"judge_ids": [1]})
        judges = client.get("/api/v1/tags/1/judges").json()

    assert [judge["name"] for judge in judges] == ["Alan", "Emmeline"]
