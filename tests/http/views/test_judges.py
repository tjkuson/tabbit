import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge(client: TestClient) -> None:
    """Add a judge from Manchester, a team from Zagreb, and a kind of conflict."""
    client.post("/", data={"name": "Manchester IV", "slug": "iv"})
    client.post("/tournaments/iv/institutions", data={"names": "Manchester\nZagreb"})
    client.post(
        "/tournaments/iv/judges",
        data={
            "name": "Emmeline Pankhurst",
            "institution_id": 1,
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/tournaments/iv/teams",
        data={
            "name": "Zagreb A",
            "first_speaker": "Nikola Tesla",
            "first_institution_id": 2,
            "second_speaker": "Ada Lovelace",
            "second_institution_id": 2,
        },
    )
    client.post(
        "/tournaments/iv/conflicts/kinds",
        data={"name": "Coach", "level": "never"},
    )


def test_judge_is_changed() -> None:
    """The list shows a judge's new details."""
    with http_client() as client:
        _add_judge(client)
        before = client.get("/tournaments/iv/judges")
        client.post(
            "/tournaments/iv/judges/1",
            data={
                "name": "Marie Stopes",
                "institution_id": "none",
                "highest_role": "trainee",
                "base_score": 3,
            },
        )
        after = client.get("/tournaments/iv/judges")

    assert "Emmeline Pankhurst" in before.text
    assert "<td>Manchester</td>" in before.text
    assert "<td>Chair</td>" in before.text
    assert "<td>8</td>" in before.text
    assert "Marie Stopes" in after.text
    assert "<td>None</td>" in after.text
    assert "<td>Trainee</td>" in after.text
    assert "<td>3</td>" in after.text


def test_institution_has_to_be_chosen() -> None:
    """Forgetting it is refused, because that would hide the judge's conflicts."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        response = client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Marie Stopes",
                "institution_id": "",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        judges = client.get("/tournaments/iv/judges")

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "0 judges" in judges.text


def test_judge_page_shows_every_conflict() -> None:
    """It says why there is each conflict, and how much it matters."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Former teammate", "level": "avoid"},
        )
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 1},
        )
        page = client.post(
            "/tournaments/iv/judges/1/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 2},
        )

    assert "rule for people from Manchester: never" in page.text
    assert "Everyone from Zagreb: Coach (never)" in page.text
    assert "Nikola Tesla (Zagreb A): Former teammate (avoid)" in page.text


def test_conflict_is_removed() -> None:
    """The judge's other conflicts are kept."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/judges/1/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 1},
        )
        first = client.post(
            "/tournaments/iv/judges/1/institution-conflicts/2/1/delete",
        )
        second = client.post("/tournaments/iv/judges/1/speaker-conflicts/1/1/delete")

    assert "Everyone from Zagreb: Coach" not in first.text
    assert "Nikola Tesla (Zagreb A): Coach" in first.text
    assert "Nikola Tesla (Zagreb A): Coach" not in second.text


def test_conflict_needs_a_kind() -> None:
    """If the director has not added a kind yet, the page links to where they can."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Marie Stopes",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        page = client.get("/tournaments/iv/judges/1")

    assert "add a kind of conflict" in page.text
    assert "Choose a speaker" not in page.text


def test_judges_with_the_same_name_can_be_told_apart() -> None:
    """The wrong one could otherwise be sent home."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Emmeline Pankhurst",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        page = client.get("/tournaments/iv/rounds/1/judges")

    assert page.text.count("Emmeline Pankhurst") == 2
    assert page.text.count("Emmeline Pankhurst (Manchester)") == 1


def test_judge_is_deleted_with_their_conflicts() -> None:
    """A judge who withdraws can be deleted, whatever has been recorded about them."""
    with http_client() as client:
        _add_judge(client)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/judges/1/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/rounds/1/judges",
            data={"available_before": [1], "rounds": "this"},
        )
        response = client.post("/tournaments/iv/judges/1/delete")

    assert response.url.path == "/tournaments/iv/judges"
    assert "0 judges" in response.text


def test_judge_is_only_found_in_their_own_tournament() -> None:
    """Another tournament's pages do not show the judge."""
    with http_client() as client:
        _add_judge(client)
        client.post("/", data={"name": "Zagreb Open", "slug": "zagrebopen"})
        response = client.get("/tournaments/zagrebopen/judges/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_round_says_how_many_judges_are_available() -> None:
    """Unticking a judge takes them out of this round and the later ones."""
    with http_client() as client:
        _add_judge(client)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        ticked = client.get("/tournaments/iv/rounds/1/judges")
        client.post(
            "/tournaments/iv/rounds/1/judges",
            data={"available_before": [1], "rounds": "this_and_later"},
        )
        unticked = client.get("/tournaments/iv/rounds/1/judges")
        later = client.get("/tournaments/iv/rounds/2")

    assert ticked.text.count("checked") == 1
    assert unticked.text.count("checked") == 0
    assert "0 judges available" in later.text
