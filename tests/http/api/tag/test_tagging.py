import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_tag(client: TestClient) -> None:
    """Add a tag, with speakers and judges in its tournament and in another one."""
    client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
    client.post("/api/v1/tournaments", json={"name": "Zagreb Open", "slug": "open"})
    client.post("/api/v1/tags", json={"name": "Novice", "tournament_id": 1})
    for tournament_id in (1, 2):
        client.post(
            "/api/v1/teams",
            json={"name": "Imperial A", "tournament_id": tournament_id},
        )
    for name, tournament_id in [("Alan", 1), ("Emmeline", 1), ("Ada", 2)]:
        client.post(
            "/api/v1/speakers",
            json={"name": name, "team_id": tournament_id, "institution_id": None},
        )
        client.post(
            "/api/v1/judges",
            json={
                "name": name,
                "tournament_id": tournament_id,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 5,
            },
        )


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_tagged_people_are_listed(role: str) -> None:
    """They are in the order that they were created, not the order of tagging."""
    with http_client() as client:
        _add_tag(client)
        client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [2]})
        response = client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1]})
        tagged = client.get(f"/api/v1/tags/1/{role}s").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert [person["name"] for person in tagged] == ["Alan", "Emmeline"]


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_tag_is_removed_from_one_person(role: str) -> None:
    """The others keep the tag, and it cannot be removed again."""
    with http_client() as client:
        _add_tag(client)
        client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1, 2]})
        removed = client.delete(f"/api/v1/tags/1/{role}s/1")
        removed_again = client.delete(f"/api/v1/tags/1/{role}s/1")
        tagged = client.get(f"/api/v1/tags/1/{role}s").json()

    assert removed.status_code == http.HTTPStatus.NO_CONTENT
    assert removed_again.status_code == http.HTTPStatus.NOT_FOUND
    assert [person["name"] for person in tagged] == ["Emmeline"]


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_person_has_a_tag_once(role: str) -> None:
    """Tagging someone who already has the tag changes nothing."""
    with http_client() as client:
        _add_tag(client)
        client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1]})
        response = client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1, 2]})
        tagged = client.get(f"/api/v1/tags/1/{role}s").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert [person["name"] for person in tagged] == ["Alan", "Emmeline"]


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_tag_can_be_given_to_nobody(role: str) -> None:
    """An empty selection is not a mistake, and nobody gets the tag."""
    with http_client() as client:
        _add_tag(client)
        response = client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": []})
        tagged = client.get(f"/api/v1/tags/1/{role}s").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert tagged == []


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_tag_stays_in_its_own_tournament(role: str) -> None:
    """If one person is in another, it says who, and none of them are tagged."""
    with http_client() as client:
        _add_tag(client)
        response = client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1, 3]})
        tagged = client.get(f"/api/v1/tags/1/{role}s").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()[f"{role}_ids"] == [3]
    assert tagged == []


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_missing_tag_cannot_be_given(role: str) -> None:
    """Nobody can have a tag that does not exist."""
    with http_client() as client:
        response = client.post(f"/api/v1/tags/1/{role}s", json={f"{role}_ids": [1]})

    assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize("role", ["speaker", "judge"])
def test_people_of_a_missing_tag_are_not_found(role: str) -> None:
    """Nothing has been added, so there is no tag 1."""
    with http_client() as client:
        response = client.get(f"/api/v1/tags/1/{role}s")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_deleting_a_tag_keeps_its_people() -> None:
    """A tag in use can be deleted, which only takes the tag away."""
    with http_client() as client:
        _add_tag(client)
        client.post("/api/v1/tags/1/speakers", json={"speaker_ids": [1]})
        client.post("/api/v1/tags/1/judges", json={"judge_ids": [1]})
        response = client.delete("/api/v1/tags/1")
        speaker = client.get("/api/v1/speakers/1")
        judge = client.get("/api/v1/judges/1")

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert speaker.status_code == http.HTTPStatus.OK
    assert judge.status_code == http.HTTPStatus.OK


def test_tag_cannot_be_deleted_while_it_decides_who_breaks() -> None:
    """It can be once the rule of the break category is about something else."""
    with http_client() as client:
        _add_tag(client)
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": 1,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {
                    "type": "tag_rule",
                    "speakers": "every",
                    "tag_ids": [1],
                },
            },
        )
        refused = client.delete("/api/v1/tags/1")
        client.patch(
            "/api/v1/break-categories/1",
            json={"eligibility": {"type": "every_team"}},
        )
        deleted = client.delete("/api/v1/tags/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/tag-in-use"
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
