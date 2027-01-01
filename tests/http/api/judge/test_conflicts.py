import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_people(client: TestClient) -> None:
    """Add two judges, and speakers from Manchester and Zagreb."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "iv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post("/api/v1/teams", json={"name": "Composite A", "tournament_id": 1})
    client.post("/api/v1/institutions", json={"name": "Manchester", "tournament_id": 1})
    client.post(
        "/api/v1/speakers",
        json={"name": "Alan Turing", "team_id": 1, "institution_id": 1},
    )
    client.post("/api/v1/institutions", json={"name": "Zagreb", "tournament_id": 1})
    client.post(
        "/api/v1/speakers",
        json={"name": "Milka Trnina", "team_id": 1, "institution_id": 2},
    )
    client.post(
        "/api/v1/judges",
        json={
            "name": "Emmeline Pankhurst",
            "tournament_id": 1,
            "institution_id": 1,
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/api/v1/judges",
        json={
            "name": "Mary Somerville",
            "tournament_id": 1,
            "institution_id": None,
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/api/v1/conflict-kinds",
        json={"name": "Coach", "level": "never", "tournament_id": 1},
    )


def test_conflicts_say_where_they_come_from() -> None:
    """A director can tell which record or rule to change."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_institution",
                    "judge_id": 1,
                    "institution_id": 2,
                },
            },
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": 2,
                },
            },
        )
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()

    assert conflicts == [
        {
            "type": "with_speaker",
            "judge_id": 1,
            "speaker_id": 1,
            "team_id": 1,
            "level": "never",
            "reason": {"type": "same_institution", "institution_id": 1},
        },
        {
            "type": "with_speaker",
            "judge_id": 1,
            "speaker_id": 2,
            "team_id": 1,
            "level": "never",
            "reason": {
                "type": "judge_institution_conflict",
                "institution_id": 2,
                "kind_id": 1,
            },
        },
        {
            "type": "with_speaker",
            "judge_id": 1,
            "speaker_id": 2,
            "team_id": 1,
            "level": "never",
            "reason": {"type": "judge_speaker_conflict", "kind_id": 1},
        },
    ]


def test_speaker_who_left_an_institution_has_a_conflict_with_its_judges() -> None:
    """The speaker is from another institution now, so the rule does not cover it."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "speaker_and_institution",
                    "speaker_id": 2,
                    "institution_id": 1,
                },
            },
        )
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()

    _, with_former_member = conflicts
    assert with_former_member == {
        "type": "with_speaker",
        "judge_id": 1,
        "speaker_id": 2,
        "team_id": 1,
        "level": "never",
        "reason": {
            "type": "speaker_institution_conflict",
            "institution_id": 1,
            "kind_id": 1,
        },
    }


def test_conflict_between_two_judges_belongs_to_both() -> None:
    """It is recorded once, whichever of the two it is recorded for."""
    with http_client() as client:
        _add_people(client)
        recorded = client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [2, 1]},
            },
        )
        recorded_again = client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [1, 2]},
            },
        )
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()

    reason = {"type": "judge_judge_conflict", "kind_id": 1}
    _, first_with_second, second_with_first = conflicts
    assert recorded.status_code == http.HTTPStatus.CREATED
    assert recorded_again.status_code == http.HTTPStatus.CONFLICT
    assert recorded_again.json()["type"] == "/problems/conflict-already-recorded"
    assert first_with_second == {
        "type": "with_judge",
        "judge_id": 1,
        "other_judge_id": 2,
        "level": "never",
        "reason": reason,
    }
    assert second_with_first == {
        "type": "with_judge",
        "judge_id": 2,
        "other_judge_id": 1,
        "level": "never",
        "reason": reason,
    }


def test_judge_has_no_conflict_with_themselves() -> None:
    """A judge's conflicts with judges are with the other judges."""
    with http_client() as client:
        _add_people(client)
        response = client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {"type": "judge_and_judge", "judge_ids": [1, 1]},
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "between", "judge_and_judge"]


def test_tournament_can_relax_the_same_institution_rule() -> None:
    """A small tournament may not have enough judges to keep them all apart."""
    with http_client() as client:
        _add_people(client)
        before = client.get("/api/v1/tournaments/1/conflicts").json()
        client.patch("/api/v1/tournaments/1", json={"same_institution_rule": "avoid"})
        after = client.get("/api/v1/tournaments/1/conflicts").json()

    assert [conflict["level"] for conflict in before] == ["never"]
    assert [conflict["level"] for conflict in after] == ["avoid"]


def test_judges_who_share_an_institution_have_a_conflict_with_each_other() -> None:
    """One is from it and the other coached it. A tournament can ignore the conflict."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_institution",
                    "judge_id": 2,
                    "institution_id": 1,
                },
            },
        )
        before = client.get("/api/v1/tournaments/1/conflicts").json()
        client.patch("/api/v1/tournaments/1", json={"panel_institution_rule": "ignore"})
        after = client.get("/api/v1/tournaments/1/conflicts").json()

    assert [conflict["reason"]["type"] for conflict in before] == [
        "same_institution",
        "shared_institution",
        "judge_institution_conflict",
        "shared_institution",
    ]
    assert before[1] == {
        "type": "with_judge",
        "judge_id": 1,
        "other_judge_id": 2,
        "level": "avoid",
        "reason": {"type": "shared_institution", "institution_id": 1},
    }
    assert [conflict["reason"]["type"] for conflict in after] == [
        "same_institution",
        "judge_institution_conflict",
    ]


def test_correcting_an_institution_keeps_recorded_conflicts() -> None:
    """Only the conflict that came from the wrong institution goes away."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": 2,
                },
            },
        )
        before = client.get("/api/v1/tournaments/1/conflicts").json()
        client.patch("/api/v1/judges/1", json={"institution_id": None})
        after = client.get("/api/v1/tournaments/1/conflicts").json()

    assert [conflict["reason"]["type"] for conflict in before] == [
        "same_institution",
        "judge_speaker_conflict",
    ]
    assert [conflict["reason"]["type"] for conflict in after] == [
        "judge_speaker_conflict"
    ]


def test_judge_can_have_two_kinds_of_conflict() -> None:
    """Recording a lesser conflict does not replace a more serious one."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/conflict-kinds",
            json={"name": "Former teammate", "level": "avoid", "tournament_id": 1},
        )
        with_speaker = {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 2}
        for kind_id in (1, 2):
            client.post(
                "/api/v1/recorded-conflicts",
                json={"kind_id": kind_id, "between": with_speaker},
            ).raise_for_status()
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()

    _, coach, teammate = conflicts
    assert (coach["reason"]["kind_id"], coach["level"]) == (1, "never")
    assert (teammate["reason"]["kind_id"], teammate["level"]) == (2, "avoid")


@pytest.mark.parametrize(
    "between",
    [
        pytest.param(
            {"type": "judge_and_institution", "judge_id": 1, "institution_id": 2},
            id="judge-and-institution",
        ),
        pytest.param(
            {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 2},
            id="judge-and-speaker",
        ),
        pytest.param(
            {"type": "judge_and_judge", "judge_ids": [1, 2]},
            id="judge-and-judge",
        ),
        pytest.param(
            {"type": "speaker_and_institution", "speaker_id": 1, "institution_id": 2},
            id="speaker-and-institution",
        ),
    ],
)
def test_conflict_is_recorded_until_it_is_removed(
    between: dict[str, str | int],
) -> None:
    """It can be recorded once, and removed once."""
    with http_client() as client:
        _add_people(client)
        conflict = {"kind_id": 1, "between": between}
        recorded = client.post("/api/v1/recorded-conflicts", json=conflict)
        location = recorded.headers["Location"]
        recorded_again = client.post("/api/v1/recorded-conflicts", json=conflict)
        saved = client.get(location)
        removed = client.delete(location)
        gone = client.get(location)
        removed_again = client.delete(location)

    assert recorded.status_code == http.HTTPStatus.CREATED
    assert recorded.json() == {"id": 1, "tournament_id": 1} | conflict
    assert saved.json() == recorded.json()
    assert recorded_again.status_code == http.HTTPStatus.CONFLICT
    assert recorded_again.json()["type"] == "/problems/conflict-already-recorded"
    assert removed.status_code == http.HTTPStatus.NO_CONTENT
    assert gone.status_code == http.HTTPStatus.NOT_FOUND
    assert removed_again.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("filters", "conflict_ids"),
    [
        pytest.param({"tournament_id": 1}, [1, 2, 3, 4], id="tournament"),
        pytest.param({"tournament_id": 1, "judge_id": 1}, [1, 2, 3], id="judge"),
        pytest.param({"tournament_id": 1, "judge_id": 2}, [3], id="other-judge"),
        pytest.param({"tournament_id": 1, "speaker_id": 1}, [2, 4], id="speaker"),
        pytest.param({"tournament_id": 2}, [], id="other-tournament"),
    ],
)
def test_recorded_conflicts_are_listed_by_who_has_them(
    filters: dict[str, int],
    conflict_ids: list[int],
) -> None:
    """A conflict between two judges is listed for each of them."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "LSE Open",
                "slug": "lse",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        for between in (
            {"type": "judge_and_institution", "judge_id": 1, "institution_id": 2},
            {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 1},
            {"type": "judge_and_judge", "judge_ids": [1, 2]},
            {"type": "speaker_and_institution", "speaker_id": 1, "institution_id": 2},
        ):
            client.post(
                "/api/v1/recorded-conflicts",
                json={"kind_id": 1, "between": between},
            ).raise_for_status()
        listed = client.get("/api/v1/recorded-conflicts", params=filters).json()

    assert [conflict["id"] for conflict in listed] == conflict_ids


def test_kind_is_kept_while_a_judge_has_it() -> None:
    """Deleting it would lose the conflict. It can be deleted once nobody has it."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_institution",
                    "judge_id": 1,
                    "institution_id": 2,
                },
            },
        )
        used = client.delete("/api/v1/conflict-kinds/1")
        client.delete("/api/v1/judges/1")
        unused = client.delete("/api/v1/conflict-kinds/1")

    assert used.json()["type"] == "/problems/conflict-kind-in-use"
    assert unused.status_code == http.HTTPStatus.NO_CONTENT


@pytest.mark.parametrize(
    ("kind_id", "between", "problem"),
    [
        pytest.param(
            1,
            {"type": "judge_and_institution", "judge_id": 1, "institution_id": 3},
            "/problems/institution-not-found",
            id="judge-and-other-institution",
        ),
        pytest.param(
            1,
            {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 3},
            "/problems/speakers-not-found",
            id="judge-and-other-speaker",
        ),
        pytest.param(
            1,
            {"type": "judge_and_judge", "judge_ids": [1, 3]},
            "/problems/judges-not-found",
            id="judge-and-other-judge",
        ),
        pytest.param(
            1,
            {"type": "speaker_and_institution", "speaker_id": 1, "institution_id": 3},
            "/problems/institution-not-found",
            id="speaker-and-other-institution",
        ),
        pytest.param(
            2,
            {"type": "judge_and_speaker", "judge_id": 1, "speaker_id": 2},
            "/problems/conflict-kind-not-found",
            id="other-kind",
        ),
        pytest.param(
            1,
            {"type": "judge_and_institution", "judge_id": 4, "institution_id": 1},
            "/problems/judges-not-found",
            id="no-judge",
        ),
        pytest.param(
            1,
            {"type": "speaker_and_institution", "speaker_id": 4, "institution_id": 1},
            "/problems/speakers-not-found",
            id="no-speaker",
        ),
    ],
)
def test_conflict_is_between_people_of_one_tournament(
    kind_id: int,
    between: dict[str, str | int],
    problem: str,
) -> None:
    """Judge 3, speaker 3, institution 3, and kind 2 are in another tournament."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "LSE Open",
                "slug": "lse",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/institutions", json={"name": "LSE", "tournament_id": 2})
        client.post("/api/v1/teams", json={"name": "LSE A", "tournament_id": 2})
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada Lovelace", "team_id": 2, "institution_id": 3},
        )
        client.post(
            "/api/v1/judges",
            json={
                "name": "Beatrice Webb",
                "tournament_id": 2,
                "institution_id": 3,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post(
            "/api/v1/conflict-kinds",
            json={"name": "Coach", "level": "never", "tournament_id": 2},
        )
        response = client.post(
            "/api/v1/recorded-conflicts",
            json={"kind_id": kind_id, "between": between},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


def test_conflicts_are_listed_for_one_tournament() -> None:
    """Another tournament's conflicts are left out."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "LSE Open",
                "slug": "lse",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        own = client.get("/api/v1/tournaments/1/conflicts").json()
        other = client.get("/api/v1/tournaments/2/conflicts").json()

    assert [conflict["speaker_id"] for conflict in own] == [1]
    assert other == []


def test_missing_tournament_has_no_conflicts() -> None:
    """An empty list would look like a tournament where anyone can judge anyone."""
    with http_client() as client:
        response = client.get("/api/v1/tournaments/1/conflicts")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
