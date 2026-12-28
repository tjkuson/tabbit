import http

import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize(
    ("path", "rule"),
    [
        ("/tournaments/iv/conflicts/same-institution", "never"),
        ("/tournaments/iv/conflicts/panel-institution", "avoid"),
    ],
)
def test_rule_about_institutions_is_changed(path: str, rule: str) -> None:
    """The page shows the new rule, which applies to every judge."""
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
        before = client.get("/tournaments/iv/conflicts")
        after = client.post(path, data={"rule": "ignore"})

    assert f'<option value="{rule}" selected>' in before.text
    assert f'<option value="{rule}" selected>' not in after.text
    assert '<option value="ignore" selected>' in after.text


def test_kind_is_added_and_changed() -> None:
    """A director decides which conflicts there are, and how much each one matters."""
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
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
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
    """A kind that a recorded conflict is of cannot be deleted."""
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
            data={"names": "Manchester\nOxford"},
        )
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Manchester A",
                "speaker_names": ["Ada Lovelace", "Alan Turing"],
                "institution_ids": [1, 1],
            },
        )
        for judge in ("Mary Somerville", "Emmeline Pankhurst"):
            client.post(
                "/tournaments/iv/judges",
                data={
                    "name": judge,
                    "institution_id": "none",
                    "highest_role": "chair",
                    "base_score": 8,
                },
            )
        for name in ("Close friend", "Coach", "Former teammate", "Alumnus", "Partner"):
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
        client.post(
            "/tournaments/iv/teams/1/speakers/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 4},
        )
        client.post(
            "/tournaments/iv/judges/1/judge-conflicts",
            data={"other_judge_id": 2, "kind_id": 5},
        )
        page = client.get("/tournaments/iv/conflicts")
        refused = client.post("/tournaments/iv/conflicts/kinds/1/delete")
        deleted = client.post("/tournaments/iv/conflicts/kinds/3/delete")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Delete Close friend" not in page.text
    assert "Delete Coach" not in page.text
    assert "Delete Alumnus" not in page.text
    assert "Delete Partner" not in page.text
    assert "Delete Former teammate" in page.text
    assert "Former teammate" not in deleted.text


def test_kind_is_only_found_in_its_own_tournament() -> None:
    """Another tournament's pages cannot delete it."""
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
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Coach", "level": "never"},
        )
        response = client.post("/tournaments/zagrebopen/conflicts/kinds/1/delete")
        kind = client.get("/api/v1/conflict-kinds/1")

    assert kind.status_code == http.HTTPStatus.OK
    assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/tournaments/iv/judges/3/conflicts/1/delete", id="judge"),
        pytest.param(
            "/tournaments/iv/teams/1/speakers/1/conflicts/1/delete",
            id="speaker",
        ),
    ],
)
def test_conflict_is_not_removed_from_the_page_of_somebody_else(path: str) -> None:
    """Judges 1 and 2 have it with each other."""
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
            "/tournaments/iv/teams",
            data={
                "name": "Manchester A",
                "speaker_names": ["Alan Turing", "Ada Lovelace"],
                "institution_ids": ["none", "none"],
            },
        )
        for judge in ("Emmeline Pankhurst", "Mary Somerville", "Milka Trnina"):
            client.post(
                "/tournaments/iv/judges",
                data={
                    "name": judge,
                    "institution_id": "none",
                    "highest_role": "chair",
                    "base_score": 8,
                },
            )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Partner", "level": "never"},
        )
        client.post(
            "/tournaments/iv/judges/1/judge-conflicts",
            data={"other_judge_id": 2, "kind_id": 1},
        )
        response = client.post(path)
        conflict = client.get("/api/v1/recorded-conflicts/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert conflict.status_code == http.HTTPStatus.OK
