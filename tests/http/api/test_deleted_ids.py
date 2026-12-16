import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize(
    ("resource", "body"),
    [
        ("tournaments", {"name": "Zagreb Open", "slug": "zagrebopen"}),
        ("teams", {"name": "Team 2", "tournament_id": 1}),
        ("speakers", {"name": "Emmeline", "team_id": 1}),
        ("judges", {"name": "Emmeline", "tournament_id": 1}),
        ("rooms", {"name": "Simon 3.40", "tournament_id": 1}),
        (
            "rounds",
            {"name": "Round 2", "sequence": 2, "tournament_id": 1},
        ),
        ("motions", {"text": "This house would", "infoslide": None, "round_id": 1}),
        ("tags", {"name": "Novice", "tournament_id": 1}),
    ],
)
def test_deleted_id_is_not_reused(
    resource: str,
    body: dict[str, str | int | None],
) -> None:
    """Reusing an ID would let a request for a deleted record change a newer one."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        client.post("/api/v1/teams", json={"name": "Team 1", "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 1",
                "sequence": 1,
                "tournament_id": 1,
            },
        )
        deleted = client.post(f"/api/v1/{resource}", json=body)
        client.delete(deleted.headers["Location"]).raise_for_status()
        new = client.post(f"/api/v1/{resource}", json=body)

    assert new.json()["id"] != deleted.json()["id"]
