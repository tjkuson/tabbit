import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_team(client: TestClient) -> None:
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
            "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
            "institution_ids": ["none", "none"],
        },
    )


def test_tag_is_given_to_a_speaker_and_taken_off() -> None:
    """A tag lists the speakers who have it."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        given = client.post("/tournaments/iv/tags/1/speakers", data={"speaker_id": 1})
        taken = client.post("/tournaments/iv/tags/1/speakers/1/delete")

    assert "Take ESL off Alan Turing" in given.text
    assert "Take ESL off Alan Turing" not in taken.text


def test_sending_the_tag_form_twice_adds_one_tag() -> None:
    """Adding a tag that is already there leaves the one tag."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        response = client.post("/tournaments/iv/tags", data={"name": "ESL"})

    assert response.text.count("<h2>ESL</h2>") == 1


def test_tag_in_a_break_rule_is_kept() -> None:
    """A tag is deleted unless a break category decides who can break by it."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        client.post("/tournaments/iv/tags", data={"name": "Novice"})
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "ESL",
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "every",
                "tag_ids": [1],
            },
        )
        page = client.get("/tournaments/iv/tags")
        refused = client.post("/tournaments/iv/tags/1/delete")
        response = client.post("/tournaments/iv/tags/2/delete")

    assert "Delete ESL" not in page.text
    assert "Delete Novice" in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "<h2>ESL</h2>" in response.text
    assert "<h2>Novice</h2>" not in response.text


def test_tag_of_a_speaker_who_is_gone_cannot_change() -> None:
    """The page was open while speaker 3 was deleted."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        given = client.post("/tournaments/iv/tags/1/speakers", data={"speaker_id": 3})
        taken = client.post("/tournaments/iv/tags/1/speakers/3/delete")

    assert given.status_code == http.HTTPStatus.CONFLICT
    assert taken.status_code == http.HTTPStatus.NOT_FOUND


def test_speaker_standings_only_take_tags_of_their_own_tournament() -> None:
    """Zagreb Open has no tag 1, which is Manchester IV's."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagreb",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.get("/tournaments/zagreb/speaker-standings?tag_ids=1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_tag_is_only_found_in_its_own_tournament() -> None:
    """A tag cannot be changed from another tournament's pages."""
    with http_client() as client:
        _add_team(client)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagreb",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.post("/tournaments/zagreb/tags/1/delete")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
