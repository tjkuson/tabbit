import http

import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/api/v1/speakers", {"name": "Ada Lovelace", "team_id": 1}),
        (
            "/api/v1/judges",
            {
                "name": "Ada Lovelace",
                "tournament_id": 1,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
    ],
)
def test_institution_is_kept_for_its_own_members(
    path: str,
    fields: dict[str, str | int],
) -> None:
    """Nobody can be from another tournament's institution, or lose their own."""
    with http_client() as client:
        for tournament_id, slug in [(1, "manchesteriv"), (2, "zagrebopen")]:
            client.post("/api/v1/tournaments", json={"name": "Open", "slug": slug})
            client.post(
                "/api/v1/institutions",
                json={"name": "Imperial", "tournament_id": tournament_id},
            )
        client.post("/api/v1/teams", json={"name": "Imperial A", "tournament_id": 1})
        refused = client.post(path, json=fields | {"institution_id": 2})
        created = client.post(path, json=fields | {"institution_id": 1})
        moved = client.patch(f"{path}/1", json={"institution_id": 2})
        in_use = client.delete("/api/v1/institutions/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert created.status_code == http.HTTPStatus.CREATED
    assert moved.status_code == http.HTTPStatus.CONFLICT
    assert in_use.status_code == http.HTTPStatus.CONFLICT


@pytest.mark.parametrize(
    ("name", "same_name"),
    [
        ("LSE", "lse"),
        ("Poznań", "POZNAŃ"),
        ("École", "E\N{COMBINING ACUTE ACCENT}cole"),
        ("Ταΰγετος", "ΤΑΫ\N{COMBINING ACUTE ACCENT}ΓΕΤΟΣ"),
        ("LSE", "\N{MATHEMATICAL BOLD CAPITAL L}SE"),
        ("King's", "King\N{RIGHT SINGLE QUOTATION MARK}s"),
        ("Imperial College", "Imperial  College"),
    ],
)
def test_institution_is_not_added_twice(name: str, same_name: str) -> None:
    """Two ways of writing one name would hide the conflicts between its members."""
    with http_client() as client:
        client.post("/api/v1/tournaments", json={"name": "LSE Open", "slug": "lse"})
        client.post("/api/v1/institutions", json={"name": name, "tournament_id": 1})
        client.post("/api/v1/institutions", json={"name": "Oxford", "tournament_id": 1})
        repeated = client.post(
            "/api/v1/institutions",
            json={"name": same_name, "tournament_id": 1},
        )
        renamed = client.patch("/api/v1/institutions/2", json={"name": same_name})
        corrected = client.patch("/api/v1/institutions/1", json={"name": same_name})

    detail = "An institution with this name already exists in this tournament."
    assert repeated.json() == {"detail": detail}
    assert renamed.json() == {"detail": detail}
    assert corrected.json()["name"] == same_name


def test_renamed_institution_gives_up_its_old_name() -> None:
    """The old name is free for another institution, and the new one is taken."""
    with http_client() as client:
        client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
        client.post("/api/v1/institutions", json={"name": "Oxford", "tournament_id": 1})
        client.patch("/api/v1/institutions/1", json={"name": "Imperial"})
        old_name = client.post(
            "/api/v1/institutions",
            json={"name": "Oxford", "tournament_id": 1},
        )
        new_name = client.post(
            "/api/v1/institutions",
            json={"name": "Imperial", "tournament_id": 1},
        )

    assert old_name.status_code == http.HTTPStatus.CREATED
    assert new_name.status_code == http.HTTPStatus.CONFLICT


def test_institution_is_found_whatever_the_capitals() -> None:
    """A search works for names with accents too."""
    with http_client() as client:
        client.post("/api/v1/tournaments", json={"name": "Poznań Open", "slug": "poz"})
        client.post("/api/v1/institutions", json={"name": "Poznań", "tournament_id": 1})
        client.post("/api/v1/institutions", json={"name": "Oxford", "tournament_id": 1})
        found = client.get("/api/v1/institutions", params={"name": "ZNAŃ"}).json()

    assert [institution["name"] for institution in found] == ["Poznań"]
