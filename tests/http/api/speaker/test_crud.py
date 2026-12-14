import http
from typing import Final

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client

TOURNAMENT_NAME: Final = "World Universities Debating Championships 2026"
TOURNAMENT_ABBREVIATION: Final = "WUDC 2026"
TEAM_NAME: Final = "Manchester Debating Union A"
TEAM_ABBREVIATION: Final = "Manchester A"
SPEAKER_NAME: Final = "Jane Doe"


def _setup_data(client: TestClient) -> tuple[int, int, int]:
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
            "name": TEAM_NAME,
            "abbreviation": TEAM_ABBREVIATION,
            "tournament_id": tournament_id,
        },
    )
    team_id = response.json()["id"]
    assert isinstance(team_id, int)
    response = client.post(
        "/api/v1/speaker/create",
        json={
            "name": SPEAKER_NAME,
            "team_id": team_id,
        },
    )
    speaker_id = response.json()["id"]
    assert isinstance(speaker_id, int)
    return tournament_id, team_id, speaker_id


def test_api_speaker_create() -> None:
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
                "name": TEAM_NAME,
                "abbreviation": TEAM_ABBREVIATION,
                "tournament_id": tournament_id,
            },
        )
        team_id = response.json()["id"]
        response = client.post(
            "/api/v1/speaker/create",
            json={
                "name": SPEAKER_NAME,
                "team_id": team_id,
            },
        )
    assert response.status_code == http.HTTPStatus.OK


def test_api_speaker_read() -> None:
    with http_client() as client:
        _tournament_id, team_id, speaker_id = _setup_data(client)
        response = client.get(f"/api/v1/speaker/{speaker_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": speaker_id,
        "name": SPEAKER_NAME,
        "team_id": team_id,
    }


def test_api_speaker_update() -> None:
    with http_client() as client:
        _tournament_id, team_id, speaker_id = _setup_data(client)
        new_name = "John Smith"
        response = client.patch(
            f"/api/v1/speaker/{speaker_id}",
            json={"name": new_name},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": speaker_id,
            "name": new_name,
            "team_id": team_id,
        }

        # Check the update persists.
        response = client.get(f"/api/v1/speaker/{speaker_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": speaker_id,
        "name": new_name,
        "team_id": team_id,
    }


def test_api_speaker_delete() -> None:
    with http_client() as client:
        _tournament_id, _team_id, speaker_id = _setup_data(client)
        response = client.delete(f"/api/v1/speaker/{speaker_id}")
        assert response.status_code == http.HTTPStatus.NO_CONTENT

        # Check the deleted speaker cannot be found.
        response = client.get(f"/api/v1/speaker/{speaker_id}")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_speaker_list_empty() -> None:
    with http_client() as client:
        response = client.get("/api/v1/speaker/")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == []


def test_api_speaker_list() -> None:
    with http_client() as client:
        _tournament_id, team_id, speaker_id = _setup_data(client)
        response = client.get("/api/v1/speaker/")
    assert response.json() == [
        {
            "id": speaker_id,
            "name": SPEAKER_NAME,
            "team_id": team_id,
        }
    ]


def test_api_speaker_list_offset() -> None:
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
            json={"name": TEAM_NAME, "tournament_id": tournament_id},
        )
        team_id = response.json()["id"]
        client.post(
            "/api/v1/speaker/create",
            json={"name": "First Speaker", "team_id": team_id},
        )
        response = client.post(
            "/api/v1/speaker/create",
            json={"name": "Last Speaker", "team_id": team_id},
        )
        last_id = response.json()["id"]
        response = client.get("/api/v1/speaker/", params={"offset": 1})
    assert response.json() == [
        {
            "id": last_id,
            "name": "Last Speaker",
            "team_id": team_id,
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
def test_speaker_list_limit(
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
        response = client.post(
            "/api/v1/team/create",
            json={"name": TEAM_NAME, "tournament_id": tournament_id},
        )
        team_id = response.json()["id"]
        for idx in range(insert_n):
            client.post(
                "/api/v1/speaker/create",
                json={"name": f"Speaker {idx}", "team_id": team_id},
            )
        response = client.get("/api/v1/speaker/", params={"limit": limit})
    assert len(response.json()) == expect_n


@pytest.mark.parametrize(
    ("insert_names", "name_filter", "expect_names"),
    [
        ([], "", []),
        ([], "Alan", []),
        (["Alan"], "", ["Alan"]),
        (["Alan", "Emmeline"], "Alan", ["Alan"]),
        (["Alan", "Emmeline"], "alan", ["Alan"]),
        (
            ["Alice Smith", "Bob Smith", "Carol Jones"],
            "Smith",
            ["Alice Smith", "Bob Smith"],
        ),
        (["Alice Smith", "Bob Smith", "Carol Jones"], "Jones", ["Carol Jones"]),
    ],
)
def test_speaker_list_name_filter(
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
        response = client.post(
            "/api/v1/team/create",
            json={"name": TEAM_NAME, "tournament_id": tournament_id},
        )
        team_id = response.json()["id"]
        for name in insert_names:
            client.post(
                "/api/v1/speaker/create",
                json={"name": name, "team_id": team_id},
            )
        response = client.get("/api/v1/speaker/", params={"name": name_filter})
    names = [speaker["name"] for speaker in response.json()]
    assert names == expect_names


def test_api_speaker_patch_empty() -> None:
    """Test patching a speaker with no fields (should not change anything)."""
    with http_client() as client:
        _tournament_id, team_id, speaker_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/speaker/{speaker_id}",
            json={},
        )
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": speaker_id,
        "name": SPEAKER_NAME,
        "team_id": team_id,
    }


def test_speaker_list_team_filter() -> None:
    with http_client() as client:
        # Create two teams with speakers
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
            json={"name": "Team 1", "tournament_id": tournament_id},
        )
        team1_id = response.json()["id"]
        response = client.post(
            "/api/v1/speaker/create",
            json={"name": "Speaker 1", "team_id": team1_id},
        )
        speaker1_id = response.json()["id"]

        response = client.post(
            "/api/v1/team/create",
            json={"name": "Team 2", "tournament_id": tournament_id},
        )
        team2_id = response.json()["id"]
        response = client.post(
            "/api/v1/speaker/create",
            json={"name": "Speaker 2", "team_id": team2_id},
        )
        speaker2_id = response.json()["id"]

        # Filter by team 1
        response = client.get("/api/v1/speaker/", params={"team_id": team1_id})
        assert len(response.json()) == 1
        assert response.json()[0]["id"] == speaker1_id

        # Filter by team 2
        response = client.get("/api/v1/speaker/", params={"team_id": team2_id})
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == speaker2_id


def test_api_speaker_get_missing() -> None:
    with http_client() as client:
        response = client.get("/api/v1/speaker/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_speaker_delete_missing() -> None:
    with http_client() as client:
        response = client.delete("/api/v1/speaker/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_speaker_patch_missing() -> None:
    with http_client() as client:
        response = client.patch("/api/v1/speaker/1", json={"name": "Missing"})
    assert response.status_code == http.HTTPStatus.NOT_FOUND
