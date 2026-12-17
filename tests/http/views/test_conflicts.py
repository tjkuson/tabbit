import http

from tabbit.testing import http_client


def test_same_institution_rule_is_changed() -> None:
    """The page shows the new rule, which applies to every judge."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        before = client.get("/tournaments/iv/conflicts")
        after = client.post(
            "/tournaments/iv/conflicts/same-institution",
            data={"rule": "ignore"},
        )

    assert '<option value="never" selected>' in before.text
    assert '<option value="ignore" selected>' in after.text


def test_kind_is_added_and_changed() -> None:
    """A director decides which conflicts there are, and how much each one matters."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Teammate", "level": "never"},
        )
        added = client.get("/api/v1/conflict-kinds/1").json()
        client.post(
            "/tournaments/iv/conflicts/kinds/1",
            data={"name": "Former teammate", "level": "avoid"},
        )
        changed = client.get("/api/v1/conflict-kinds/1").json()

    assert (added["name"], added["level"]) == ("Teammate", "never")
    assert (changed["name"], changed["level"]) == ("Former teammate", "avoid")


def test_kind_needs_its_own_name() -> None:
    """The page explains that the name is taken, for a new kind or a renamed one."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        for name in ("Coach", "Former teammate"):
            client.post(
                "/tournaments/iv/conflicts/kinds",
                data={"name": name, "level": "never"},
            )
        added = client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Coach", "level": "avoid"},
        )
        renamed = client.post(
            "/tournaments/iv/conflicts/kinds/2",
            data={"name": "Coach", "level": "avoid"},
        )

    assert added.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a kind of conflict called "Coach"' in added.text
    assert renamed.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a kind of conflict called "Coach"' in renamed.text


def test_only_an_unused_kind_can_be_deleted() -> None:
    """The page does not offer to delete a kind that a judge has a conflict of."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        client.post("/tournaments/iv/institutions", data={"names": "Manchester"})
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Manchester A",
                "first_speaker": "Ada Lovelace",
                "first_institution_id": 1,
                "second_speaker": "Alan Turing",
                "second_institution_id": 1,
            },
        )
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Marie Stopes",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        for name in ("Close friend", "Coach", "Former teammate"):
            client.post(
                "/tournaments/iv/conflicts/kinds",
                data={"name": name, "level": "avoid"},
            )
        client.post(
            "/tournaments/iv/judges/1/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 1, "kind_id": 2},
        )
        page = client.get("/tournaments/iv/conflicts")
        deleted = client.post("/tournaments/iv/conflicts/kinds/3/delete")

    assert "Delete Close friend" not in page.text
    assert "Delete Coach" not in page.text
    assert "Delete Former teammate" in page.text
    assert "Former teammate" not in deleted.text


def test_kind_is_only_found_in_its_own_tournament() -> None:
    """Another tournament's pages cannot delete it."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        client.post(
            "/",
            data={"name": "Zagreb Open", "slug": "zagrebopen", "rounds": 1},
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Coach", "level": "never"},
        )
        response = client.post("/tournaments/zagrebopen/conflicts/kinds/1/delete")
        kind = client.get("/api/v1/conflict-kinds/1")

    assert kind.status_code == http.HTTPStatus.OK
    assert response.status_code == http.HTTPStatus.NOT_FOUND
