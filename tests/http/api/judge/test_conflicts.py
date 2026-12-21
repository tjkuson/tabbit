import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_people(client: TestClient) -> None:
    """Add two judges, and speakers from Manchester and Zagreb.

    Manchester and its speaker have ID 1, and Zagreb and its speaker have ID 2.
    Judge 1 is from Manchester, and judge 2 has no institution.
    """
    client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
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
            "name": "Marie Stopes",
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
        client.put("/api/v1/judges/1/institution-conflicts/2/1")
        client.put("/api/v1/judges/1/speaker-conflicts/2/1")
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
    """The speaker is from Zagreb now, so the tournament's rule does not cover it."""
    with http_client() as client:
        _add_people(client)
        client.put("/api/v1/speakers/2/institution-conflicts/1/1")
        recorded = client.get("/api/v1/speakers/2/institution-conflicts").json()
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()

    _, with_former_member = conflicts
    assert recorded == [{"institution_id": 1, "kind_id": 1}]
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
        recorded = client.put("/api/v1/judges/2/judge-conflicts/1/1")
        recorded_again = client.put("/api/v1/judges/1/judge-conflicts/2/1")
        of_first = client.get("/api/v1/judges/1/judge-conflicts").json()
        of_second = client.get("/api/v1/judges/2/judge-conflicts").json()
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()
        client.delete("/api/v1/judges/1/judge-conflicts/2/1")
        left = client.get("/api/v1/judges/2/judge-conflicts").json()

    reason = {"type": "judge_judge_conflict", "kind_id": 1}
    _, first_with_second, second_with_first = conflicts
    assert recorded.status_code == http.HTTPStatus.CREATED
    assert recorded_again.status_code == http.HTTPStatus.NO_CONTENT
    assert of_first == [{"judge_id": 2, "kind_id": 1}]
    assert of_second == [{"judge_id": 1, "kind_id": 1}]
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
    assert left == []


def test_judge_has_no_conflict_with_themselves() -> None:
    """A judge's conflicts with judges are with the other judges."""
    with http_client() as client:
        _add_people(client)
        response = client.put("/api/v1/judges/1/judge-conflicts/1/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/same-judge"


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
    """One is from Manchester and the other coached it. A tournament can ignore it."""
    with http_client() as client:
        _add_people(client)
        client.put("/api/v1/judges/2/institution-conflicts/1/1")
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
        client.put("/api/v1/judges/1/speaker-conflicts/2/1")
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


@pytest.mark.parametrize(
    ("path", "other"),
    [
        ("/api/v1/judges/1/institution-conflicts", {"institution_id": 2}),
        ("/api/v1/judges/1/speaker-conflicts", {"speaker_id": 2}),
    ],
)
def test_judge_can_have_two_kinds_of_conflict(path: str, other: dict[str, int]) -> None:
    """Recording a lesser conflict does not replace a more serious one."""
    with http_client() as client:
        _add_people(client)
        client.post(
            "/api/v1/conflict-kinds",
            json={"name": "Former teammate", "level": "avoid", "tournament_id": 1},
        )
        client.put(f"{path}/2/1")
        client.put(f"{path}/2/2")
        both = client.get(path).json()
        conflicts = client.get("/api/v1/tournaments/1/conflicts").json()
        client.delete(f"{path}/2/2")
        one = client.get(path).json()

    _, coach, teammate = conflicts
    assert both == [other | {"kind_id": 1}, other | {"kind_id": 2}]
    assert (coach["reason"]["kind_id"], coach["level"]) == (1, "never")
    assert (teammate["reason"]["kind_id"], teammate["level"]) == (2, "avoid")
    assert one == [other | {"kind_id": 1}]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/judges/1/institution-conflicts/2/1",
        "/api/v1/judges/1/speaker-conflicts/2/1",
        "/api/v1/judges/1/judge-conflicts/2/1",
        "/api/v1/speakers/1/institution-conflicts/2/1",
    ],
)
def test_conflict_is_recorded_and_removed_once(path: str) -> None:
    """Saying it twice does no harm, and then there is only one to remove."""
    with http_client() as client:
        _add_people(client)
        recorded = client.put(path)
        recorded_again = client.put(path)
        removed = client.delete(path)
        removed_again = client.delete(path)

    assert recorded.status_code == http.HTTPStatus.CREATED
    assert recorded_again.status_code == http.HTTPStatus.NO_CONTENT
    assert removed.status_code == http.HTTPStatus.NO_CONTENT
    assert removed_again.status_code == http.HTTPStatus.NOT_FOUND


def test_kind_is_kept_while_a_judge_has_it() -> None:
    """Deleting it would lose the conflict. It can be deleted once nobody has it."""
    with http_client() as client:
        _add_people(client)
        client.put("/api/v1/judges/1/institution-conflicts/2/1")
        used = client.delete("/api/v1/conflict-kinds/1")
        client.delete("/api/v1/judges/1")
        unused = client.delete("/api/v1/conflict-kinds/1")

    assert used.json()["type"] == "/problems/conflict-kind-in-use"
    assert unused.status_code == http.HTTPStatus.NO_CONTENT


@pytest.mark.parametrize(
    ("path", "detail"),
    [
        ("/api/v1/judges/1/institution-conflicts/3/1", "Institution not found."),
        ("/api/v1/judges/1/institution-conflicts/2/2", "Kind of conflict not found."),
        ("/api/v1/judges/1/speaker-conflicts/3/1", "Speaker not found."),
        ("/api/v1/judges/1/speaker-conflicts/2/2", "Kind of conflict not found."),
        ("/api/v1/judges/1/judge-conflicts/3/1", "Other judge not found."),
        ("/api/v1/judges/1/judge-conflicts/2/2", "Kind of conflict not found."),
        ("/api/v1/speakers/1/institution-conflicts/3/1", "Institution not found."),
        ("/api/v1/speakers/1/institution-conflicts/2/2", "Kind of conflict not found."),
    ],
)
def test_conflict_stays_in_its_own_tournament(path: str, detail: str) -> None:
    """Nobody can have a conflict with something from another tournament."""
    with http_client() as client:
        _add_people(client)
        client.post("/api/v1/tournaments", json={"name": "LSE Open", "slug": "lse"})
        client.post("/api/v1/institutions", json={"name": "LSE", "tournament_id": 2})
        client.post("/api/v1/teams", json={"name": "LSE A", "tournament_id": 2})
        speaker = client.post(
            "/api/v1/speakers",
            json={"name": "Ada Lovelace", "team_id": 2, "institution_id": 3},
        )
        judge = client.post(
            "/api/v1/judges",
            json={
                "name": "Beatrice Webb",
                "tournament_id": 2,
                "institution_id": 3,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        kind = client.post(
            "/api/v1/conflict-kinds",
            json={"name": "Coach", "level": "never", "tournament_id": 2},
        )
        response = client.put(path)

    assert speaker.json()["id"] == 3
    assert judge.json()["id"] == 3
    assert kind.json()["id"] == 2
    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(
    ("method", "path"),
    [
        (http.HTTPMethod.GET, "/api/v1/judges/1/institution-conflicts"),
        (http.HTTPMethod.PUT, "/api/v1/judges/1/institution-conflicts/1/1"),
        (http.HTTPMethod.GET, "/api/v1/judges/1/speaker-conflicts"),
        (http.HTTPMethod.PUT, "/api/v1/judges/1/speaker-conflicts/1/1"),
        (http.HTTPMethod.GET, "/api/v1/judges/1/judge-conflicts"),
        (http.HTTPMethod.PUT, "/api/v1/judges/1/judge-conflicts/2/1"),
    ],
)
def test_missing_judge_has_no_conflicts(method: http.HTTPMethod, path: str) -> None:
    """The conflicts of a judge who does not exist cannot be listed or recorded."""
    with http_client() as client:
        response = client.request(method, path)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Judge not found."


@pytest.mark.parametrize(
    ("method", "path"),
    [
        (http.HTTPMethod.GET, "/api/v1/speakers/1/institution-conflicts"),
        (http.HTTPMethod.PUT, "/api/v1/speakers/1/institution-conflicts/1/1"),
    ],
)
def test_missing_speaker_has_no_conflicts(method: http.HTTPMethod, path: str) -> None:
    """The conflicts of a speaker who does not exist cannot be listed or recorded."""
    with http_client() as client:
        response = client.request(method, path)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Speaker not found."


def test_conflicts_are_listed_for_one_tournament() -> None:
    """Another tournament's conflicts are left out."""
    with http_client() as client:
        _add_people(client)
        client.post("/api/v1/tournaments", json={"name": "LSE Open", "slug": "lse"})
        own = client.get("/api/v1/tournaments/1/conflicts").json()
        other = client.get("/api/v1/tournaments/2/conflicts").json()

    assert [conflict["speaker_id"] for conflict in own] == [1]
    assert other == []


def test_missing_tournament_has_no_conflicts() -> None:
    """An empty list would look like a tournament where anyone can judge anyone."""
    with http_client() as client:
        response = client.get("/api/v1/tournaments/1/conflicts")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
