import http
from typing import Final

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client

TOURNAMENT_NAME: Final = "World Universities Debating Championships 2026"
TOURNAMENT_ABBREVIATION: Final = "WUDC 2026"
TEAM_NAME: Final = "Manchester Debating Union A"
TEAM_ABBREVIATION: Final = "Manchester A"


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
        "/api/v1/team/create",
        json={
            "name": TOURNAMENT_NAME,
            "abbreviation": TOURNAMENT_ABBREVIATION,
            "tournament_id": tournament_id,
        },
    )
    team_id = response.json()["id"]
    assert isinstance(team_id, int)
    return tournament_id, team_id


def test_api_team_create() -> None:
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
            "/api/v1/team/create",
            json={
                "name": TOURNAMENT_NAME,
                "abbreviation": TOURNAMENT_ABBREVIATION,
                "tournament_id": tournament_id,
            },
        )
    assert response.status_code == http.HTTPStatus.OK


def test_api_team_read() -> None:
    with http_client() as client:
        tournament_id, team_id = _setup_data(client)
        response = client.get(f"/api/v1/team/{team_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": team_id,
        "name": TOURNAMENT_NAME,
        "abbreviation": TOURNAMENT_ABBREVIATION,
        "tournament_id": tournament_id,
    }


@pytest.mark.parametrize(
    "abbreviation",
    [
        "MDU A",
        None,
    ],
)
def test_api_team_update(
    abbreviation: str | None,
) -> None:
    with http_client() as client:
        tournament_id, team_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/team/{team_id}",
            json={"abbreviation": abbreviation},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": team_id,
            "name": TOURNAMENT_NAME,
            "abbreviation": abbreviation,
            "tournament_id": tournament_id,
        }

        # Check the update persists.
        response = client.get(f"/api/v1/team/{team_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": team_id,
        "name": TOURNAMENT_NAME,
        "abbreviation": abbreviation,
        "tournament_id": tournament_id,
    }


def test_api_team_delete() -> None:
    with http_client() as client:
        _tournament_id, team_id = _setup_data(client)
        response = client.delete(f"/api/v1/team/{team_id}")
        assert response.status_code == http.HTTPStatus.NO_CONTENT

        # Check the deleted team cannot be found.
        response = client.get(f"/api/v1/team/{team_id}")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_team_list_empty() -> None:
    with http_client() as client:
        response = client.get("/api/v1/team/")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == []


def test_api_team_list() -> None:
    with http_client() as client:
        tournament_id, team_id = _setup_data(client)
        response = client.get("/api/v1/team/")
    assert response.json() == [
        {
            "id": team_id,
            "name": TOURNAMENT_NAME,
            "abbreviation": TOURNAMENT_ABBREVIATION,
            "tournament_id": tournament_id,
        }
    ]


def test_api_team_list_offset() -> None:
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
            "/api/v1/team/create",
            json={"name": "First Team", "tournament_id": tournament_id},
        )
        response = client.post(
            "/api/v1/team/create",
            json={"name": "Last Team", "tournament_id": tournament_id},
        )
        last_id = response.json()["id"]
        response = client.get("/api/v1/team/", params={"offset": 1})
    assert response.json() == [
        {
            "id": last_id,
            "name": "Last Team",
            "abbreviation": None,
            "tournament_id": tournament_id,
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
def test_team_list_limit(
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
                "/api/v1/team/create",
                json={"name": f"Team {idx}", "tournament_id": tournament_id},
            )
        response = client.get("/api/v1/team/", params={"limit": limit})
    assert len(response.json()) == expect_n


@pytest.mark.parametrize(
    ("insert_names", "name_filter", "expect_names"),
    [
        ([], "", []),
        ([], "Zagreb A", []),
        (["Zagreb A"], "", ["Zagreb A"]),
        (["Zagreb A", "Manchester A"], "Zagreb A", ["Zagreb A"]),
        (["Zagreb A", "Manchester A"], "zagreb a", ["Zagreb A"]),
        (["Oxford AB", "LSE AB", "LSE CD"], "LSE", ["LSE AB", "LSE CD"]),
        (["Oxford AB", "LSE AB", "LSE CD"], "AB", ["Oxford AB", "LSE AB"]),
    ],
)
def test_team_list_name_filter(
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
        for name in insert_names:
            client.post(
                "/api/v1/team/create",
                json={"name": name, "tournament_id": tournament_id},
            )
        response = client.get("/api/v1/team/", params={"name": name_filter})
    names = [team["name"] for team in response.json()]
    assert names == expect_names


def test_team_search_treats_symbols_as_text() -> None:
    """A percent sign is not a wildcard."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for name in ("100% Zagreb", "Zagreb A"):
            client.post(
                "/api/v1/team/create",
                json={"name": name, "tournament_id": 1},
            )
        teams = client.get("/api/v1/team/", params={"name": "%"}).json()

    assert [team["name"] for team in teams] == ["100% Zagreb"]


def test_team_list_tournament_filter() -> None:
    with http_client() as client:
        # Create two tournaments with teams
        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        tournament1_id = response.json()["id"]
        response = client.post(
            "/api/v1/team/create",
            json={"name": "Team 1", "tournament_id": tournament1_id},
        )
        team1_id = response.json()["id"]

        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Zagreb Open", "slug": "zagrebopen"},
        )
        tournament2_id = response.json()["id"]
        response = client.post(
            "/api/v1/team/create",
            json={"name": "Team 2", "tournament_id": tournament2_id},
        )
        team2_id = response.json()["id"]

        # Filter by tournament 1
        response = client.get(
            "/api/v1/team/",
            params={"tournament_id": tournament1_id},
        )
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == team1_id

        # Filter by tournament 2
        response = client.get(
            "/api/v1/team/",
            params={"tournament_id": tournament2_id},
        )
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == team2_id


def test_api_team_get_missing() -> None:
    with http_client() as client:
        response = client.get("/api/v1/team/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_team_delete_missing() -> None:
    with http_client() as client:
        response = client.delete("/api/v1/team/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_team_patch_missing() -> None:
    with http_client() as client:
        response = client.patch("/api/v1/team/1", json={"abbreviation": None})
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_team_create_duplicate_name_in_tournament() -> None:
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

        # Create first team
        response = client.post(
            "/api/v1/team/create",
            json={
                "name": TEAM_NAME,
                "abbreviation": TEAM_ABBREVIATION,
                "tournament_id": tournament_id,
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Attempt to create duplicate team with same name in same tournament
        response = client.post(
            "/api/v1/team/create",
            json={
                "name": TEAM_NAME,
                "abbreviation": "Different Abbreviation",
                "tournament_id": tournament_id,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "A team with this name already exists in this tournament.",
    }


def test_api_team_patch_duplicate_name_in_tournament() -> None:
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

        # Create first team
        response = client.post(
            "/api/v1/team/create",
            json={
                "name": TEAM_NAME,
                "abbreviation": TEAM_ABBREVIATION,
                "tournament_id": tournament_id,
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Create second team with different name
        response = client.post(
            "/api/v1/team/create",
            json={
                "name": "Oxford Union A",
                "abbreviation": "Oxford A",
                "tournament_id": tournament_id,
            },
        )
        assert response.status_code == http.HTTPStatus.OK
        team_id = response.json()["id"]

        # Attempt to patch second team to have same name as first team
        response = client.patch(
            f"/api/v1/team/{team_id}",
            json={"name": TEAM_NAME},
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "A team with this name already exists in this tournament.",
    }
