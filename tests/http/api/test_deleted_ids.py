import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize(
    ("resource", "body"),
    [
        ("tournaments", {"name": "Zagreb Open", "slug": "zagrebopen"}),
        ("team", {"name": "Team 2", "tournament_id": 1}),
        ("speaker", {"name": "Emmeline", "team_id": 1}),
        ("judge", {"name": "Emmeline", "tournament_id": 1}),
        (
            "round",
            {"name": "Round 2", "sequence": 2, "status": "draft", "tournament_id": 1},
        ),
        ("motion", {"text": "This house would", "infoslide": None, "round_id": 1}),
        ("tag", {"name": "Novice", "tournament_id": 1}),
    ],
)
def test_deleted_id_is_not_reused(
    resource: str,
    body: dict[str, str | int | None],
) -> None:
    """Reusing an ID would let a request for a deleted record change a newer one."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/team/create", json={"name": "Team 1", "tournament_id": 1})
        client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "sequence": 1,
                "status": "draft",
                "tournament_id": 1,
            },
        )
        deleted_id = client.post(f"/api/v1/{resource}/create", json=body).json()["id"]
        client.delete(f"/api/v1/{resource}/{deleted_id}").raise_for_status()
        new_id = client.post(f"/api/v1/{resource}/create", json=body).json()["id"]

    assert new_id != deleted_id


def test_deleted_debate_id_is_not_reused() -> None:
    """A request for a debate in a deleted draw cannot reach the new one."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for number in range(4):
            client.post(
                "/api/v1/team/create",
                json={"name": f"Team {number}", "tournament_id": 1},
            )
        client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "sequence": 1,
                "status": "draft",
                "tournament_id": 1,
            },
        )
        [deleted_debate] = client.post("/api/v1/round/1/draw").json()
        client.delete("/api/v1/round/1/draw").raise_for_status()
        [new_debate] = client.post("/api/v1/round/1/draw").json()

    assert new_debate["id"] != deleted_debate["id"]
