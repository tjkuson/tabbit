import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_tags(client: TestClient) -> None:
    """Add two tags and two speakers, with a tag and a speaker in another tournament."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "iv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Zagreb Open",
            "slug": "open",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for name, tournament_id in [("Novice", 1), ("ESL", 1), ("Novice", 2)]:
        client.post(
            "/api/v1/tags",
            json={"name": name, "tournament_id": tournament_id},
        )
    for tournament_id in (1, 2):
        client.post(
            "/api/v1/teams",
            json={"name": "Imperial A", "tournament_id": tournament_id},
        )
    for name, team_id in [("Alan", 1), ("Emmeline", 1), ("Ada", 2)]:
        client.post(
            "/api/v1/speakers",
            json={"name": name, "team_id": team_id, "institution_id": None},
        )


def test_speaker_is_given_tags_in_place_of_the_ones_before() -> None:
    """The tags are in order of ID, and are the same when the speaker is read."""
    with http_client() as client:
        _add_tags(client)
        given = client.patch("/api/v1/speakers/1", json={"tag_ids": [2, 1]}).json()
        client.patch("/api/v1/speakers/1", json={"tag_ids": [2]})
        saved = client.get("/api/v1/speakers/1").json()

    assert given["tag_ids"] == [1, 2]
    assert saved["tag_ids"] == [2]


def test_speakers_are_listed_by_tag() -> None:
    """A speaker can start with a tag."""
    with http_client() as client:
        _add_tags(client)
        client.post(
            "/api/v1/speakers",
            json={
                "name": "Marie",
                "team_id": 1,
                "institution_id": None,
                "tag_ids": [1],
            },
        )
        response = client.get(
            "/api/v1/speakers",
            params={"tournament_id": 1, "tag_id": 1},
        )

    assert [speaker["name"] for speaker in response.json()] == ["Marie"]


def test_tag_stays_in_its_own_tournament() -> None:
    """It says which tags are in another tournament, and the speaker gets none."""
    with http_client() as client:
        _add_tags(client)
        created = client.post(
            "/api/v1/speakers",
            json={
                "name": "Marie",
                "team_id": 1,
                "institution_id": None,
                "tag_ids": [1, 3],
            },
        )
        response = client.patch("/api/v1/speakers/1", json={"tag_ids": [1, 3]})
        speaker = client.get("/api/v1/speakers/1").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/tags-not-found"
    assert response.json()["tag_ids"] == [3]
    assert created.status_code == http.HTTPStatus.CONFLICT
    assert created.json() == response.json()
    assert speaker["tag_ids"] == []


def test_deleting_a_tag_keeps_its_speakers() -> None:
    """A tag in use can be deleted, which only takes the tag away."""
    with http_client() as client:
        _add_tags(client)
        client.patch("/api/v1/speakers/1", json={"tag_ids": [1, 2]})
        response = client.delete("/api/v1/tags/1")
        speaker = client.get("/api/v1/speakers/1").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert speaker["tag_ids"] == [2]


def test_tag_cannot_be_deleted_while_it_decides_who_breaks() -> None:
    """It can be once the rule of the break category is about something else."""
    with http_client() as client:
        _add_tags(client)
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
