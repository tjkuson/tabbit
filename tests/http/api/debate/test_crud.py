import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_two_rounds(client: TestClient) -> None:
    """Draw round 1 of two tournaments, each with eight teams."""
    for tournament_id, (name, slug) in enumerate(
        [("Manchester IV", "manchesteriv"), ("Zagreb Open", "zagrebopen")],
        start=1,
    ):
        client.post(
            "/api/v1/tournaments",
            json={
                "name": name,
                "slug": slug,
                "regulations": {"format": "british_parliamentary"},
            },
        )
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
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        response = client.get("/api/v1/debates/2")

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == debates[1]


def test_missing_debate_is_not_found() -> None:
    """Getting a debate that does not exist returns 404."""
    with http_client() as client:
        response = client.get("/api/v1/debates/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Debate not found."


def test_debates_are_listed_with_their_judges() -> None:
    """The judges of each debate are in order of ID, each with their role."""
    with http_client() as client:
        _draw_two_rounds(client)
        for name in ("Emmeline Pankhurst", "Mary Somerville"):
            client.post(
                "/api/v1/judges",
                json={
                    "name": name,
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
                        "judge_id": judge_id,
                        "origin": {"type": "unplaced"},
                        "destination": {"type": "seat", "debate_id": 2, "role": role},
                    }
                    for judge_id, role in [(2, "chair"), (1, "panellist")]
                ],
            },
        ).raise_for_status()
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        of_judge = client.get(
            "/api/v1/debates",
            params={"tournament_id": 1, "judge_id": 1},
        ).json()

    assert [debate["judges"] for debate in debates] == [
        [],
        [{"judge_id": 1, "role": "panellist"}, {"judge_id": 2, "role": "chair"}],
    ]
    assert of_judge == [debates[1]]


@pytest.mark.parametrize(
    "filters",
    [
        pytest.param({"tournament_id": 2}, id="tournament"),
        pytest.param({"tournament_id": 2, "round_id": 2}, id="round"),
    ],
)
def test_debates_are_listed_by_tournament_and_round(filters: dict[str, int]) -> None:
    """Round 2 is the only round of tournament 2."""
    with http_client() as client:
        _draw_two_rounds(client)
        response = client.get("/api/v1/debates", params=filters)

    assert [debate["id"] for debate in response.json()] == [3, 4]


def test_debates_are_listed_by_team() -> None:
    """A team is in one debate of its round."""
    with http_client() as client:
        _draw_two_rounds(client)
        first = client.get("/api/v1/debates/1").json()
        response = client.get(
            "/api/v1/debates",
            params={
                "tournament_id": 1,
                "team_id": first["team_ids"]["opening_government"],
            },
        )

    assert response.json() == [first]
