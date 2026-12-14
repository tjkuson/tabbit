import http
from typing import Final

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client

NAME: Final = "World Universities Debating Championships 2026"
ABBREVIATION: Final = "WUDC 2026"
SLUG: Final = "wudc2026"


def _setup_data(client: TestClient) -> int:
    response = client.post(
        "/api/v1/tournaments/create",
        json={
            "name": NAME,
            "abbreviation": ABBREVIATION,
            "slug": SLUG,
        },
    )
    tournament_id = response.json()["id"]
    assert isinstance(tournament_id, int)
    return tournament_id


def test_api_tournament_create() -> None:
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": NAME,
                "abbreviation": ABBREVIATION,
                "slug": SLUG,
            },
        )
    assert response.status_code == http.HTTPStatus.OK


def test_api_tournament_read() -> None:
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.get(f"/api/v1/tournaments/{tournament_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": tournament_id,
        "name": NAME,
        "abbreviation": ABBREVIATION,
        "slug": SLUG,
    }


@pytest.mark.parametrize(
    "abbreviation",
    [
        "Worlds 2026",
        None,
    ],
)
def test_api_tournament_update(
    abbreviation: str | None,
) -> None:
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/tournaments/{tournament_id}",
            json={"abbreviation": abbreviation},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json() == {
            "id": tournament_id,
            "name": NAME,
            "abbreviation": abbreviation,
            "slug": SLUG,
        }

        # Check the update persists.
        response = client.get(f"/api/v1/tournaments/{tournament_id}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {
        "id": tournament_id,
        "name": NAME,
        "abbreviation": abbreviation,
        "slug": SLUG,
    }


def test_api_tournament_delete() -> None:
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.delete(f"/api/v1/tournaments/{tournament_id}")
        assert response.status_code == http.HTTPStatus.NO_CONTENT

        # Check the deleted tournament cannot be found.
        response = client.get(f"/api/v1/tournaments/{tournament_id}")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_tournament_list_empty() -> None:
    with http_client() as client:
        response = client.get("/api/v1/tournaments/")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == []


def test_api_tournament_list() -> None:
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.get("/api/v1/tournaments/")
    assert response.json() == [
        {
            "id": tournament_id,
            "name": NAME,
            "abbreviation": ABBREVIATION,
            "slug": SLUG,
        }
    ]


def test_api_tournament_list_offset() -> None:
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        response = client.post(
            "/api/v1/tournaments/create",
            json={"name": "Oxford IV", "slug": "oxfordiv"},
        )
        last_id = response.json()["id"]
        response = client.get("/api/v1/tournaments/", params={"offset": 1})
    json_response = response.json()
    # Check that we have the correct tournament
    assert len(json_response) == 1
    assert json_response[0]["id"] == last_id
    assert json_response[0]["name"] == "Oxford IV"
    assert json_response[0]["abbreviation"] is None
    assert json_response[0]["slug"] == "oxfordiv"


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
def test_tournament_list_limit(
    insert_n: int,
    limit: int,
    expect_n: int,
) -> None:
    with http_client() as client:
        for year in range(2026, 2026 + insert_n):
            client.post(
                "/api/v1/tournaments/create",
                json={"name": f"Manchester IV {year}", "slug": f"manchesteriv{year}"},
            )
        response = client.get("/api/v1/tournaments/", params={"limit": limit})
    assert len(response.json()) == expect_n


@pytest.mark.parametrize(
    ("insert_names", "name_filter", "expect_names"),
    [
        ([], "", []),
        ([], "Zagreb Open", []),
        (["Zagreb Open"], "", ["Zagreb Open"]),
        (["Zagreb Open", "Trinity IV"], "Zagreb Open", ["Zagreb Open"]),
        (["Zagreb Open", "Trinity IV"], "zagreb open", ["Zagreb Open"]),
        (["Oxford IV", "LSE Open", "Cambridge IV"], "LSE", ["LSE Open"]),
        (
            ["Oxford IV", "LSE Open", "Cambridge IV"],
            "IV",
            ["Oxford IV", "Cambridge IV"],
        ),
    ],
)
def test_tournament_list_name_filter(
    insert_names: list[str],
    name_filter: str,
    expect_names: list[str],
) -> None:
    with http_client() as client:
        for number, name in enumerate(insert_names):
            client.post(
                "/api/v1/tournaments/create",
                json={"name": name, "slug": f"tournament{number}"},
            )
        response = client.get(
            "/api/v1/tournaments/",
            params={"name": name_filter},
        )
    names = [tournament["name"] for tournament in response.json()]
    assert names == expect_names


def test_api_tournament_patch_name() -> None:
    with http_client() as client:
        tournament_id = _setup_data(client)
        new_name = "Updated Tournament Name"
        response = client.patch(
            f"/api/v1/tournaments/{tournament_id}",
            json={"name": new_name},
        )
    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["name"] == new_name


def test_api_tournament_get_missing() -> None:
    with http_client() as client:
        response = client.get("/api/v1/tournaments/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_tournament_delete_missing() -> None:
    with http_client() as client:
        response = client.delete("/api/v1/tournaments/1")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_tournament_patch_missing() -> None:
    with http_client() as client:
        response = client.patch(
            "/api/v1/tournaments/1",
            json={"abbreviation": None},
        )
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_tournament_slug_unique_constraint() -> None:
    """Duplicate slugs return 409 Conflict."""
    with http_client() as client:
        # Create first tournament
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": "Manchester IV 2026",
                "slug": "manchesteriv",
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Try to create second tournament with same slug
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": "Manchester IV 2027",
                "slug": "manchesteriv",
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "A tournament with this slug already exists.",
    }


@pytest.mark.parametrize(
    "invalid_slug",
    [
        pytest.param("zagreb-open", id="kebab"),
        pytest.param("zagreb open", id="whitespace"),
        pytest.param("ZagrebOpen", id="uppercase"),
        pytest.param("zagreb/open", id="forward-slash"),
        pytest.param("zagreb*open", id="asterisk"),
        pytest.param("poznańopen", id="accent"),
        pytest.param("", id="empty"),
    ],
)
def test_api_tournament_slug_validation(
    invalid_slug: str,
) -> None:
    """Slug validation rejects invalid characters."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": "Zagreb Open",
                "slug": invalid_slug,
            },
        )
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_ENTITY


def test_api_tournament_get_by_slug() -> None:
    """Tournament can be retrieved by slug."""
    with http_client() as client:
        # Create a tournament
        tournament_id = _setup_data(client)

        # Get by slug
        response = client.get(f"/api/v1/tournaments/by-slug/{SLUG}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["id"] == tournament_id
    assert response.json()["slug"] == SLUG


def test_api_tournament_get_by_slug_not_found() -> None:
    """404 returned when getting a non-existent tournament by slug."""
    with http_client() as client:
        response = client.get("/api/v1/tournaments/by-slug/nonexistent")
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_api_tournament_patch_slug() -> None:
    """Tournament slug can be updated via PATCH."""
    with http_client() as client:
        tournament_id = _setup_data(client)

        # Patch the slug
        new_slug = "sofiawudc2026"
        response = client.patch(
            f"/api/v1/tournaments/{tournament_id}",
            json={"slug": new_slug},
        )
        assert response.status_code == http.HTTPStatus.OK
        assert response.json()["slug"] == new_slug

        # Verify it was updated
        response = client.get(f"/api/v1/tournaments/{tournament_id}")
        assert response.json()["slug"] == new_slug

        # Verify get by new slug works
        response = client.get(f"/api/v1/tournaments/by-slug/{new_slug}")
    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["id"] == tournament_id


def test_tournament_can_keep_its_slug() -> None:
    """A form can send every field, including a slug that has not changed."""
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/tournaments/{tournament_id}",
            json={"name": "Manchester IV", "slug": SLUG},
        )

    assert response.status_code == http.HTTPStatus.OK


def test_api_tournament_patch_slug_duplicate() -> None:
    """Patching a tournament to have a duplicate slug returns 409 Conflict."""
    with http_client() as client:
        # Create first tournament
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
            },
        )
        assert response.status_code == http.HTTPStatus.OK

        # Create second tournament
        response = client.post(
            "/api/v1/tournaments/create",
            json={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
            },
        )
        assert response.status_code == http.HTTPStatus.OK
        tournament_2_id = response.json()["id"]

        # Try to patch second tournament to have the same slug as the first
        response = client.patch(
            f"/api/v1/tournaments/{tournament_2_id}",
            json={"slug": "manchesteriv"},
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {
        "detail": "A tournament with this slug already exists.",
    }


@pytest.mark.parametrize("field", ["name", "slug"])
def test_api_tournament_patch_null_non_nullable_rejected(
    field: str,
) -> None:
    """Explicitly passing null for a non-nullable field returns 422."""
    with http_client() as client:
        tournament_id = _setup_data(client)
        response = client.patch(
            f"/api/v1/tournaments/{tournament_id}",
            json={field: None},
        )
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
