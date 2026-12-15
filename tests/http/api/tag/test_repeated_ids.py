import http

from tabbit.testing import http_client


def test_repeated_judge_is_tagged_once() -> None:
    """Repeating a judge in a request makes no difference."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/judge/create", json={"name": "Alan", "tournament_id": 1})
        client.post("/api/v1/tag/create", json={"name": "Expert", "tournament_id": 1})
        response = client.post("/api/v1/tag/1/judges", json={"judge_ids": [1, 1]})
        judges = client.get("/api/v1/tag/1/judges").json()

    assert response.status_code == http.HTTPStatus.OK
    assert [judge["id"] for judge in judges] == [1]
