import http
from typing import Final

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client

TOURNAMENT_NAME: Final = "World Universities Debating Championships 2026"
TOURNAMENT_ABBREVIATION: Final = "WUDC 2026"
ROUND_NAME: Final = "Round 1"
ROUND_ABBREVIATION: Final = "R1"
ROUND_SEQUENCE: Final = 1
ROUND_STATUS: Final = "draft"


def _setup_data(client: TestClient) -> tuple[int, int]:
    response = client.post(
        "/api/v1/tournaments/create",
        json={
            "name": TOURNAMENT_NAME,
            "abbreviation": TOURNAMENT_ABBREVIATION,
            "slug": "wudc2026",
        },
    )
    tournament_id = response.json()["id"]
    assert isinstance(tournament_id, int)
    response = client.post(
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
    return tournament_id, round_id


def test_api_round_create() -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": ROUND_NAME,
                "abbreviation": ROUND_ABBREVIATION,
                "tournament_id": tournament_id,
                "sequence": ROUND_SEQUENCE,
                "status": ROUND_STATUS,
            },
        )
    assert response.status_code == http.HTTPStatus.OK


def test_rounds_start_from_one() -> None:
    """A round cannot come before the first one."""
    with http_client() as client:
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 0",
                "sequence": 0,
                "status": "draft",
                "tournament_id": 1,
            },
        )

    [error] = response.json()["detail"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "sequence"]


def test_api_round_read() -> None:
    with http_client() as client:
        tournament_id, round_id = _setup_data(client)
        response = client.get(f"/api/v1/round/{round_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": round_id,
        "name": ROUND_NAME,
        "abbreviation": ROUND_ABBREVIATION,
        "tournament_id": tournament_id,
        "sequence": ROUND_SEQUENCE,
        "status": ROUND_STATUS,
    }


@pytest.mark.parametrize(
    "abbreviation",
    [
        "R1",
        None,
    ],
)
def test_api_round_update(
    abbreviation: str | None,
) -> None:
    with http_client() as client:
        tournament_id, round_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/round/{round_id}",
            json={"abbreviation": abbreviation},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": round_id,
            "name": ROUND_NAME,
            "abbreviation": abbreviation,
            "tournament_id": tournament_id,
            "sequence": ROUND_SEQUENCE,
            "status": ROUND_STATUS,
        }

        # Check the update persists.
        response = client.get(f"/api/v1/round/{round_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": round_id,
        "name": ROUND_NAME,
        "abbreviation": abbreviation,
        "tournament_id": tournament_id,
        "sequence": ROUND_SEQUENCE,
        "status": ROUND_STATUS,
    }


def test_api_round_delete() -> None:
    with http_client() as client:
        _tournament_id, round_id = _setup_data(client)
        response = client.delete(f"/api/v1/round/{round_id}")
        assert response.status_code == http.HTTPStatus.NO_CONTENT

        # Check the deleted round cannot be found.
        response = client.get(f"/api/v1/round/{round_id}")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_round_list_empty() -> None:
    with http_client() as client:
        response = client.get("/api/v1/round/")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == []


def test_api_round_list() -> None:
    with http_client() as client:
        tournament_id, round_id = _setup_data(client)
        response = client.get("/api/v1/round/")
    assert response.json() == [
        {
            "id": round_id,
            "name": ROUND_NAME,
            "abbreviation": ROUND_ABBREVIATION,
            "tournament_id": tournament_id,
            "sequence": ROUND_SEQUENCE,
            "status": ROUND_STATUS,
        }
    ]


def test_api_round_list_offset() -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]
        client.post(
            "/api/v1/round/create",
            json={
                "name": "First Round",
                "tournament_id": tournament_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Last Round",
                "tournament_id": tournament_id,
                "sequence": 2,
                "status": "draft",
            },
        )
        last_id = response.json()["id"]
        response = client.get("/api/v1/round/", params={"offset": 1})
    assert response.json() == [
        {
            "id": last_id,
            "name": "Last Round",
            "abbreviation": None,
            "tournament_id": tournament_id,
            "sequence": 2,
            "status": "draft",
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
def test_round_list_limit(
    insert_n: int,
    limit: int,
    expect_n: int,
) -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]
        for idx in range(insert_n):
            client.post(
                "/api/v1/round/create",
                json={
                    "name": f"Round {idx}",
                    "tournament_id": tournament_id,
                    "sequence": idx + 1,
                    "status": "draft",
                },
            )
        response = client.get("/api/v1/round/", params={"limit": limit})
    assert len(response.json()) == expect_n


@pytest.mark.parametrize(
    ("insert_names", "name_filter", "expect_names"),
    [
        ([], "", []),
        ([], "Round 1", []),
        (["Round 1"], "", ["Round 1"]),
        (["Round 1", "Grand Final"], "Round 1", ["Round 1"]),
        (["Round 1", "Grand Final"], "round 1", ["Round 1"]),
        (["Round 1", "Round 2", "Semi-Final"], "Round", ["Round 1", "Round 2"]),
        (["Round 1", "Round 2", "Semi-Final"], "Final", ["Semi-Final"]),
    ],
)
def test_round_list_name_filter(
    insert_names: list[str],
    name_filter: str,
    expect_names: list[str],
) -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]
        for idx, name in enumerate(insert_names):
            client.post(
                "/api/v1/round/create",
                json={
                    "name": name,
                    "tournament_id": tournament_id,
                    "sequence": idx + 1,
                    "status": "draft",
                },
            )
        response = client.get("/api/v1/round/", params={"name": name_filter})
    names = [round_["name"] for round_ in response.json()]
    assert names == expect_names


@pytest.mark.parametrize(
    ("insert_statuses", "status_filter", "expect_count"),
    [
        ([], "draft", 0),
        (["draft"], "draft", 1),
        (["draft", "ready"], "draft", 1),
        (["draft", "draft"], "draft", 2),
        (["draft", "ready"], "in_progress", 0),
    ],
)
def test_round_list_status_filter(
    insert_statuses: list[str],
    status_filter: str,
    expect_count: int,
) -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]
        for idx, status in enumerate(insert_statuses):
            client.post(
                "/api/v1/round/create",
                json={
                    "name": f"Round {idx}",
                    "tournament_id": tournament_id,
                    "sequence": idx + 1,
                    "status": status,
                },
            )
        response = client.get("/api/v1/round/", params={"status": status_filter})
    assert len(response.json()) == expect_count


def test_round_list_tournament_filter() -> None:
    with http_client() as client:
        # Create two tournaments with rounds
        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        tournament1_id = response.json()["id"]
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "tournament_id": tournament1_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        round1_id = response.json()["id"]

        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        tournament2_id = response.json()["id"]
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "tournament_id": tournament2_id,
                "sequence": 1,
                "status": "draft",
            },
        )
        round2_id = response.json()["id"]

        # Filter by tournament 1
        response = client.get(
            "/api/v1/round/",
            params={"tournament_id": tournament1_id},
        )
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == round1_id

        # Filter by tournament 2
        response = client.get(
            "/api/v1/round/",
            params={"tournament_id": tournament2_id},
        )
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == round2_id


def test_api_round_patch_name() -> None:
    with http_client() as client:
        _tournament_id, round_id = _setup_data(client)
        new_name = "Updated Round Name"
        response = client.patch(
            f"/api/v1/round/{round_id}",
            json={"name": new_name},
        )
    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["name"] == new_name


def test_api_round_patch_status() -> None:
    with http_client() as client:
        _tournament_id, round_id = _setup_data(client)
        new_status = "ready"
        response = client.patch(
            f"/api/v1/round/{round_id}",
            json={"status": new_status},
        )
    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["status"] == new_status


def test_api_round_get_missing() -> None:
    with http_client() as client:
        response = client.get("/api/v1/round/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_round_delete_missing() -> None:
    with http_client() as client:
        response = client.delete("/api/v1/round/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_round_patch_missing() -> None:
    with http_client() as client:
        response = client.patch("/api/v1/round/1", json={"abbreviation": None})
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_round_create_duplicate_sequence_in_tournament() -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]

        # Create first round
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": ROUND_NAME,
                "abbreviation": ROUND_ABBREVIATION,
                "tournament_id": tournament_id,
                "sequence": ROUND_SEQUENCE,
                "status": ROUND_STATUS,
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Attempt to create duplicate round with same sequence in same tournament
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Different Round Name",
                "abbreviation": "DR",
                "tournament_id": tournament_id,
                "sequence": ROUND_SEQUENCE,
                "status": ROUND_STATUS,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "Resource already exists"}


def test_api_round_patch_duplicate_sequence_in_tournament() -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "slug": "wudc2026",
            },
        )
        tournament_id = response.json()["id"]

        # Create first round
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": ROUND_NAME,
                "abbreviation": ROUND_ABBREVIATION,
                "tournament_id": tournament_id,
                "sequence": ROUND_SEQUENCE,
                "status": ROUND_STATUS,
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Create second round with different sequence
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 2",
                "abbreviation": "R2",
                "tournament_id": tournament_id,
                "sequence": 2,
                "status": ROUND_STATUS,
            },
        )
        assert response.status_code == http.HTTPStatus.OK
        round_id = response.json()["id"]

        # Attempt to patch second round to have same sequence as first round
        response = client.patch(
            f"/api/v1/round/{round_id}",
            json={"sequence": ROUND_SEQUENCE},
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "Resource already exists"}
