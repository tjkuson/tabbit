import http

from tabbit.testing import http_client


def test_speaker_cannot_have_a_tag_from_another_tournament() -> None:
    """If one speaker is in another tournament, none of them are tagged."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        for tournament_id in (1, 2):
            client.post(
                "/api/v1/teams",
                json={"name": "Imperial A", "tournament_id": tournament_id},
            )
        client.post("/api/v1/speakers", json={"name": "Alan", "team_id": 1})
        client.post("/api/v1/speakers", json={"name": "Emmeline", "team_id": 2})
        client.post("/api/v1/tags", json={"name": "Novice", "tournament_id": 1})
        response = client.post("/api/v1/tags/1/speakers", json={"speaker_ids": [1, 2]})
        speakers = client.get("/api/v1/tags/1/speakers").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "Speakers not found in the tag's tournament: [2].",
    }
    assert speakers == []


def test_judge_cannot_have_a_tag_from_another_tournament() -> None:
    """If one judge is in another tournament, none of them are tagged."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post(
            "/api/v1/tournaments",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        client.post("/api/v1/judges", json={"name": "Alan", "tournament_id": 1})
        client.post(
            "/api/v1/judges",
            json={"name": "Emmeline", "tournament_id": 2},
        )
        client.post("/api/v1/tags", json={"name": "Expert", "tournament_id": 1})
        response = client.post("/api/v1/tags/1/judges", json={"judge_ids": [1, 2]})
        judges = client.get("/api/v1/tags/1/judges").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert judges == []
