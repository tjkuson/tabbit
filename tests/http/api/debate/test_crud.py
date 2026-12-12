import http
from typing import Final

import httpx
import pytest

from tabbit.testing import http_client

TOURNAMENT_NAME: Final = "World Universities Debating Championships 2026"
TOURNAMENT_ABBREVIATION: Final = "WUDC 2026"
ROUND_NAME: Final = "Round 1"
ROUND_ABBREVIATION: Final = "R1"
ROUND_SEQUENCE: Final = 1
ROUND_STATUS: Final = "draft"


async def _setup_data(client: httpx.AsyncClient) -> tuple[int, int, int]:
    response = await client.post(
        "/api/v1/tournaments/create",
        json={
            "name": TOURNAMENT_NAME,
            "abbreviation": TOURNAMENT_ABBREVIATION,
        },
    )
    tournament_id = response.json()["id"]
    assert isinstance(tournament_id, int)
    response = await client.post(
        "/api/v1/round/create",
        json={
            "name": ROUND_NAME,
            "abbreviation": ROUND_ABBREVIATION,
            "tournament_id": tournament_id,
            "sequence": ROUND_SEQUENCE,
            "status": ROUND_STATUS,
        },
    )
    round_id = response.json()["id"]
    assert isinstance(round_id, int)
    response = await client.post(
        "/api/v1/debate/create",
        json={
            "round_id": round_id,
        },
    )
    debate_id = response.json()["id"]
    assert isinstance(debate_id, int)
    return tournament_id, round_id, debate_id


@pytest.mark.asyncio
async def test_api_debate_create() -> None:
    async with http_client() as client:
        response = await client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
            },
        )
        tournament_id = response.json()["id"]
        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": ROUND_NAME,
                "abbreviation": ROUND_ABBREVIATION,
                "tournament_id": tournament_id,
                "sequence": ROUND_SEQUENCE,
                "status": ROUND_STATUS,
            },
        )
        round_id = response.json()["id"]
        response = await client.post(
            "/api/v1/debate/create",
            json={
                "round_id": round_id,
            },
        )
        assert response.status_code == http.HTTPStatus.OK


@pytest.mark.asyncio
async def test_api_debate_read() -> None:
    async with http_client() as client:
        _tournament_id, round_id, debate_id = await _setup_data(client)
        response = await client.get(f"/api/v1/debate/{debate_id}")
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": debate_id,
            "round_id": round_id,
        }


@pytest.mark.asyncio
async def test_api_debate_update() -> None:
    async with http_client() as client:
        tournament_id, _round_id, debate_id = await _setup_data(client)
        # Create a second round
        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 2",
                "abbreviation": "R2",
                "tournament_id": tournament_id,
                "sequence": 2,
                "status": ROUND_STATUS,
            },
        )
        second_round_id = response.json()["id"]
        response = await client.patch(
            f"/api/v1/debate/{debate_id}",
            json={"round_id": second_round_id},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": debate_id,
            "round_id": second_round_id,
        }

        # Check the update persists.
        response = await client.get(f"/api/v1/debate/{debate_id}")
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": debate_id,
            "round_id": second_round_id,
        }


@pytest.mark.asyncio
async def test_api_debate_delete() -> None:
    async with http_client() as client:
        _tournament_id, _round_id, debate_id = await _setup_data(client)
        response = await client.delete(f"/api/v1/debate/{debate_id}")
        assert response.status_code == http.HTTPStatus.NO_CONTENT

        # Check the deleted debate cannot be found.
        response = await client.get(f"/api/v1/debate/{debate_id}")
        assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.asyncio
async def test_api_debate_list_empty() -> None:
    async with http_client() as client:
        response = await client.get("/api/v1/debate/")
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == []


@pytest.mark.asyncio
async def test_api_debate_list() -> None:
    async with http_client() as client:
        _tournament_id, round_id, debate_id = await _setup_data(client)
        response = await client.get("/api/v1/debate/")
        assert response.json() == [
            {
                "id": debate_id,
                "round_id": round_id,
            }
        ]


@pytest.mark.asyncio
async def test_api_debate_list_offset() -> None:
    async with http_client() as client:
        response = await client.post(
            "/api/v1/tournaments/create",
            json={"name": TOURNAMENT_NAME, "abbreviation": TOURNAMENT_ABBREVIATION},
        )
        tournament_id = response.json()["id"]
        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": "First Round",
                "tournament_id": tournament_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        round_id = response.json()["id"]
        _ = await client.post(
            "/api/v1/debate/create",
            json={
                "round_id": round_id,
            },
        )
        response = await client.post(
            "/api/v1/debate/create",
            json={
                "round_id": round_id,
            },
        )
        last_id = response.json()["id"]
        response = await client.get("/api/v1/debate/", params={"offset": 1})
        assert response.json() == [
            {
                "id": last_id,
                "round_id": round_id,
            }
        ]


@pytest.mark.parametrize(
    ("insert_n", "limit", "expect_n"),
    [
        (0, 0, 0),
        (0, 1, 0),
        (1, 0, 0),
        (1, 2, 1),
        (2, 1, 1),
        (1, 1, 1),
    ],
)
@pytest.mark.asyncio
async def test_debate_list_limit(
    insert_n: int,
    limit: int,
    expect_n: int,
) -> None:
    async with http_client() as client:
        response = await client.post(
            "/api/v1/tournaments/create",
            json={"name": TOURNAMENT_NAME, "abbreviation": TOURNAMENT_ABBREVIATION},
        )
        tournament_id = response.json()["id"]
        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": ROUND_NAME,
                "tournament_id": tournament_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        round_id = response.json()["id"]
        for _ in range(insert_n):
            _ = await client.post(
                "/api/v1/debate/create",
                json={
                    "round_id": round_id,
                },
            )
        response = await client.get("/api/v1/debate/", params={"limit": limit})
        assert len(response.json()) == expect_n


@pytest.mark.asyncio
async def test_api_debate_patch_empty() -> None:
    """Test patching a debate with no fields (should not change anything)."""
    async with http_client() as client:
        _tournament_id, round_id, debate_id = await _setup_data(client)
        response = await client.patch(
            f"/api/v1/debate/{debate_id}",
            json={},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": debate_id,
            "round_id": round_id,
        }


@pytest.mark.asyncio
async def test_debate_list_round_filter() -> None:
    async with http_client() as client:
        # Create two rounds with debates
        response = await client.post(
            "/api/v1/tournaments/create",
            json={"name": TOURNAMENT_NAME, "abbreviation": TOURNAMENT_ABBREVIATION},
        )
        tournament_id = response.json()["id"]

        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "tournament_id": tournament_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        round1_id = response.json()["id"]
        response = await client.post(
            "/api/v1/debate/create",
            json={"round_id": round1_id},
        )
        debate1_id = response.json()["id"]

        response = await client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 2",
                "tournament_id": tournament_id,
                "sequence": 2,
                "status": "draft",
            },
        )
        round2_id = response.json()["id"]
        response = await client.post(
            "/api/v1/debate/create",
            json={"round_id": round2_id},
        )
        debate2_id = response.json()["id"]

        # Filter by round 1
        response = await client.get("/api/v1/debate/", params={"round_id": round1_id})
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == debate1_id

        # Filter by round 2
        response = await client.get("/api/v1/debate/", params={"round_id": round2_id})
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == debate2_id


@pytest.mark.asyncio
async def test_api_debate_get_missing() -> None:
    async with http_client() as client:
        response = await client.get("/api/v1/debate/1")
        assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.asyncio
async def test_api_debate_delete_missing() -> None:
    async with http_client() as client:
        response = await client.delete("/api/v1/debate/1")
        assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.asyncio
async def test_api_debate_patch_missing() -> None:
    async with http_client() as client:
        response = await client.patch("/api/v1/debate/1", json={"round_id": 1})
        assert response.status_code == http.HTTPStatus.NOT_FOUND
