import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_two_rounds(client: TestClient) -> None:
    """Draw round 1 of two tournaments, each with eight teams.

    The rounds have IDs 1 and 2.
    """
    for tournament_id, (name, slug) in enumerate(
        [("Manchester IV", "manchesteriv"), ("Zagreb Open", "zagrebopen")],
        start=1,
    ):
        client.post("/api/v1/tournaments", json={"name": name, "slug": slug})
        for number in range(8):
            client.post(
                "/api/v1/teams",
                json={"name": f"Team {number}", "tournament_id": tournament_id},
            )
        for room in ("Simon 3.40", "Simon 3.41"):
            client.post(
                "/api/v1/rooms",
                json={"name": room, "tournament_id": tournament_id},
            )
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 1",
                "sequence": 1,
                "tournament_id": tournament_id,
            },
        )
        client.post(f"/api/v1/rounds/{tournament_id}/draw")


def test_get_debate() -> None:
    """Getting a debate returns the same data as listing it."""
    with http_client() as client:
        _draw_two_rounds(client)
        debates = client.get("/api/v1/debates").json()
        response = client.get("/api/v1/debates/2")

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == debates[1]


def test_missing_debate_is_not_found() -> None:
    """Getting a debate that does not exist returns 404."""
    with http_client() as client:
        response = client.get("/api/v1/debates/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Debate not found."}


def test_list_debates_by_page() -> None:
    """The limit and offset choose which debates are listed."""
    with http_client() as client:
        _draw_two_rounds(client)
        response = client.get("/api/v1/debates", params={"limit": 2, "offset": 1})

    assert [debate["id"] for debate in response.json()] == [2, 3]


def test_list_debates_in_a_round() -> None:
    """Filtering by round leaves out the debates in other rounds."""
    with http_client() as client:
        _draw_two_rounds(client)
        response = client.get("/api/v1/debates", params={"round_id": 2})

    assert [debate["id"] for debate in response.json()] == [3, 4]
