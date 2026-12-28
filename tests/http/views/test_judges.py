import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge(client: TestClient) -> None:
    """Add a judge from Manchester, a team from Zagreb, and a kind of conflict."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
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
            "speaker_names": ["Milka Trnina", "Ada Lovelace"],
            "institution_ids": [2, 2],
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
                "name": "Mary Somerville",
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
    assert "Mary Somerville" in after.text
    assert "<td>None</td>" in after.text
    assert "<td>Trainee</td>" in after.text
    assert "<td>3</td>" in after.text


def test_institution_has_to_be_chosen() -> None:
    """Forgetting it is refused, because that would hide the judge's conflicts."""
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
        response = client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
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

    zagreb = "Every speaker from Zagreb, or with a conflict with it: Coach (never)"
    assert "rule for speakers from Manchester: never" in page.text
    assert "share an institution with this judge: avoid" in page.text
    assert zagreb in page.text
    assert "Milka Trnina (Zagreb A): Former teammate (avoid)" in page.text


def test_sending_a_conflict_form_twice_records_one_conflict() -> None:
    """Recording a conflict that is already there leaves the one conflict."""
    with http_client() as client:
        _add_judge(client)
        form = {"speaker_id": 1, "kind_id": 1}
        client.post("/tournaments/iv/judges/1/speaker-conflicts", data=form)
        page = client.post("/tournaments/iv/judges/1/speaker-conflicts", data=form)

    assert page.status_code == http.HTTPStatus.OK
    assert page.text.count("Milka Trnina (Zagreb A): Coach (never)") == 1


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
        first = client.post("/tournaments/iv/judges/1/conflicts/1/delete")
        second = client.post("/tournaments/iv/judges/1/conflicts/2/delete")

    assert "Every speaker from Zagreb, or with a conflict with it" not in first.text
    assert "Milka Trnina (Zagreb A): Coach" in first.text
    assert "Milka Trnina (Zagreb A): Coach" not in second.text


def test_conflict_between_two_judges_is_on_both_of_their_pages() -> None:
    """Each of them has it with the other, and either of them can have it removed."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Partner", "level": "never"},
        )
        recorded = client.post(
            "/tournaments/iv/judges/1/judge-conflicts",
            data={"other_judge_id": 2, "kind_id": 2},
        )
        other_page = client.get("/tournaments/iv/judges/2")
        removed = client.post("/tournaments/iv/judges/2/conflicts/1/delete")
        page = client.get("/tournaments/iv/judges/1")

    assert "Mary Somerville (judge): Partner (never)" in recorded.text
    assert "Emmeline Pankhurst (judge): Partner (never)" in other_page.text
    assert "Emmeline Pankhurst (judge): Partner" not in removed.text
    assert "Mary Somerville (judge): Partner" not in page.text


def test_judge_cannot_have_a_conflict_with_themselves() -> None:
    """A form that names the judge as the other judge is refused."""
    with http_client() as client:
        _add_judge(client)
        response = client.post(
            "/tournaments/iv/judges/1/judge-conflicts",
            data={"other_judge_id": 1, "kind_id": 1},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT


@pytest.mark.parametrize(
    ("path", "form"),
    [
        (
            "/tournaments/iv/judges",
            {
                "name": "Mary Somerville",
                "institution_id": 3,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
        (
            "/tournaments/iv/judges/1",
            {
                "name": "Mary Somerville",
                "institution_id": 3,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
        (
            "/tournaments/iv/judges/1/institution-conflicts",
            {"institution_id": 3, "kind_id": 1},
        ),
        ("/tournaments/iv/judges/1/speaker-conflicts", {"speaker_id": 3, "kind_id": 1}),
        ("/tournaments/iv/judges/1/speaker-conflicts", {"speaker_id": 1, "kind_id": 2}),
        (
            "/tournaments/iv/judges/1/judge-conflicts",
            {"other_judge_id": 2, "kind_id": 1},
        ),
    ],
)
def test_judge_form_cannot_choose_what_is_gone(
    path: str,
    form: dict[str, str | int],
) -> None:
    """Choosing something that was deleted after the page was opened is refused."""
    with http_client() as client:
        _add_judge(client)
        response = client.post(path, data=form)
        judges = client.get("/tournaments/iv/judges")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed" in response.text
    assert "Mary Somerville" not in judges.text


def test_conflict_needs_a_kind() -> None:
    """If the director has not added a kind yet, the page links to where they can."""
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
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        page = client.get("/tournaments/iv/judges/1")

    assert "add a kind of conflict" in page.text
    assert "Choose a speaker" not in page.text


def test_judge_is_deleted_with_their_conflicts() -> None:
    """A judge who withdraws can be deleted, whatever has been recorded about them."""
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
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        ).raise_for_status()
        response = client.post("/tournaments/iv/judges/1/delete")
        page = client.get("/tournaments/iv/judges/1")

    assert response.url.path == "/tournaments/iv/judges"
    assert "0 judges" in response.text
    assert page.status_code == http.HTTPStatus.NOT_FOUND


def test_judge_is_only_found_in_their_own_tournament() -> None:
    """Another tournament's pages do not show the judge."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.get("/tournaments/zagrebopen/judges/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_score_is_changed_after_a_round_from_the_judge_page() -> None:
    """The list of judges and the judge break show the score after every round."""
    with http_client() as client:
        _add_judge(client)
        changed = client.post(
            "/tournaments/iv/judges/1/score-changes",
            data={"round_id": 1, "score": 6},
        )
        judges = client.get("/tournaments/iv/judges")
        judge_break = client.get("/tournaments/iv/judge-break")
        removed = client.post("/tournaments/iv/judges/1/score-changes/1/delete")

    judges_text = " ".join(judges.text.split())
    assert "After Round 1: 6" in changed.text
    assert "<td>8</td> <td>6</td>" in judges_text
    assert "Emmeline Pankhurst (Manchester, chair, score 6)" in judge_break.text
    assert "After Round 1: 6" not in removed.text


def test_score_cannot_change_after_a_round_of_another_tournament() -> None:
    """Round 2 is the first round of the Zagreb Open."""
    with http_client() as client:
        _add_judge(client)
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.post(
            "/tournaments/iv/judges/1/score-changes",
            data={"round_id": 2, "score": 6},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
