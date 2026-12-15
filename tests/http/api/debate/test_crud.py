import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_two_rounds(client: TestClient) -> None:
    """Draw rounds 1 and 2 of a tournament that has eight teams."""
    client.post(
        "/api/v1/tournaments/create",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for number in range(8):
        client.post(
            "/api/v1/team/create",
            json={"name": f"Team {number}", "tournament_id": 1},
        )
    for sequence in (1, 2):
        client.post(
            "/api/v1/round/create",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "status": "draft",
                "tournament_id": 1,
            },
        )
        client.post(f"/api/v1/round/{sequence}/draw")


def test_get_debate() -> None:
    """Getting a debate returns the same data as listing it."""
    with http_client() as client:
        _draw_two_rounds(client)
        debates = client.get("/api/v1/debate/").json()
        response = client.get("/api/v1/debate/2")

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == debates[1]


def test_missing_debate_is_not_found() -> None:
    """Getting a debate that does not exist returns 404."""
    with http_client() as client:
        response = client.get("/api/v1/debate/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Debate not found."}


def test_list_debates_by_page() -> None:
    """The limit and offset choose which debates are listed."""
    with http_client() as client:
        _draw_two_rounds(client)
        response = client.get("/api/v1/debate/", params={"limit": 2, "offset": 1})

    assert [debate["id"] for debate in response.json()] == [2, 3]


def test_list_debates_in_a_round() -> None:
    """Filtering by round leaves out the debates in other rounds."""
    with http_client() as client:
        _draw_two_rounds(client)
        response = client.get("/api/v1/debate/", params={"round_id": 2})

    assert [debate["id"] for debate in response.json()] == [3, 4]
