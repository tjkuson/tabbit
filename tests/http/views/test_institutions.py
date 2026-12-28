import http

from tabbit.testing import http_client


def test_institutions_are_added_once() -> None:
    """A column copied from a list of teams repeats each one, in differing capitals."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/institutions", data={"names": "Zagreb"})
        client.post(
            "/tournaments/iv/institutions",
            data={"names": "ZAGREB\r\n\r\n Manchester \r\nmanchester\r\nOxford"},
        )
        institutions = client.get(
            "/api/v1/institutions", params={"tournament_id": 1}
        ).json()

    assert [institution["name"] for institution in institutions] == [
        "Manchester",
        "Oxford",
        "Zagreb",
    ]


def test_institution_is_renamed() -> None:
    """The list shows the new name, and refuses one that is taken."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/institutions", data={"names": "Mancester\nOxford"})
        renamed = client.post(
            "/tournaments/iv/institutions/1",
            data={"name": "Manchester"},
        )
        refused = client.post("/tournaments/iv/institutions/1", data={"name": "Oxford"})

    assert "Mancester" not in renamed.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already an institution called "Oxford"' in refused.text


def test_institution_is_only_deleted_from_its_own_tournament() -> None:
    """Another tournament's page cannot delete it."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/institutions", data={"names": "Oxford"})
        refused = client.post("/tournaments/zagrebopen/institutions/1/delete")
        deleted = client.post("/tournaments/iv/institutions/1/delete")

    assert refused.status_code == http.HTTPStatus.NOT_FOUND
    assert "0 institutions" in deleted.text


def test_only_an_unused_institution_can_be_deleted() -> None:
    """An institution that a speaker or judge has a link to cannot be deleted."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post(
            "/tournaments/iv/institutions",
            data={"names": "Imperial\nManchester\nOxford\nZagreb\nCambridge"},
        )
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Imperial A",
                "speaker_names": ["Ada Lovelace", "Alan Turing"],
                "institution_ids": [1, 1],
            },
        )
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": 2,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Coach", "level": "never"},
        )
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 3, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/teams/1/speakers/1/institution-conflicts",
            data={"institution_id": 4, "kind_id": 1},
        )
        page = client.get("/tournaments/iv/institutions")
        refused = client.post("/tournaments/iv/institutions/1/delete")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Delete Imperial" not in page.text
    assert "Delete Manchester" not in page.text
    assert "Delete Oxford" not in page.text
    assert "Delete Zagreb" not in page.text
    assert "Delete Cambridge" in page.text
