import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge_and_rounds(client: TestClient) -> None:
    """Add a judge with a base score of 5, and five rounds.

    Rounds 1 to 3 are preliminary. Round 4 is the semi-final and round 5 the final.
    """
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "iv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    client.post(
        "/api/v1/judges",
        json={
            "name": "Emmeline Pankhurst",
            "tournament_id": 1,
            "institution_id": None,
            "highest_role": "chair",
            "base_score": 5,
        },
    )
    for sequence in (1, 2, 3):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )
    for sequence, name in ((1, "Semi-final"), (2, "Final")):
        client.post(
            "/api/v1/rounds",
            json={
                "name": name,
                "sequence": sequence,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )


def test_score_changes_are_listed_in_the_order_of_their_rounds() -> None:
    """The change after round 1 is saved last, and the one after round 2 replaced."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        saved = client.put("/api/v1/judges/1/score-changes/2", json={"score": 8})
        replaced = client.put("/api/v1/judges/1/score-changes/2", json={"score": 9})
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 3})
        changes = client.get("/api/v1/judges/1/score-changes").json()

    assert saved.status_code == http.HTTPStatus.CREATED
    assert replaced.status_code == http.HTTPStatus.OK
    assert replaced.json() == {"round_id": 2, "score": 9}
    assert changes == [{"round_id": 1, "score": 3}, {"round_id": 2, "score": 9}]


def test_current_score_is_from_after_the_last_round_that_changed_it() -> None:
    """Judge 1's is from after the semi-final. Judge 2 has their base score."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.post(
            "/api/v1/judges",
            json={
                "name": "Dorothy Hodgkin",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "panellist",
                "base_score": 7,
            },
        )
        client.put("/api/v1/judges/1/score-changes/4", json={"score": 9})
        client.put("/api/v1/judges/1/score-changes/3", json={"score": 2})
        first = client.get("/api/v1/judges/1").json()
        second = client.get("/api/v1/judges/2").json()

    assert (first["base_score"], first["current_score"]) == (5, 9)
    assert (second["base_score"], second["current_score"]) == (7, 7)


def test_judge_with_no_score_changes_has_their_new_base_score() -> None:
    """The director can correct a base score that they entered wrongly."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        response = client.patch("/api/v1/judges/1", json={"base_score": 8})

    assert response.json()["base_score"] == 8
    assert response.json()["current_score"] == 8


def test_deleted_change_gives_the_score_before_it_back() -> None:
    """A change can be deleted once."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 8})
        before = client.get("/api/v1/judges/1").json()
        deleted = client.delete("/api/v1/judges/1/score-changes/1")
        after = client.get("/api/v1/judges/1").json()
        repeated = client.delete("/api/v1/judges/1/score-changes/1")

    assert before["current_score"] == 8
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert after["current_score"] == 5
    assert repeated.status_code == http.HTTPStatus.NOT_FOUND


def test_score_change_goes_with_its_round() -> None:
    """The judge's score changed after round 2, so they have their base score again."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/2", json={"score": 8})
        client.delete("/api/v1/rounds/2").raise_for_status()
        judge = client.get("/api/v1/judges/1").json()

    assert judge["current_score"] == 5


def test_missing_judge_has_no_score_changes() -> None:
    """There is no judge 2."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        response = client.get("/api/v1/judges/2/score-changes")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("url", "detail"),
    [
        pytest.param(
            "/api/v1/judges/2/score-changes/1",
            "Judge not found.",
            id="no-judge",
        ),
        pytest.param(
            "/api/v1/judges/1/score-changes/6",
            "Round not found.",
            id="round-of-another-tournament",
        ),
    ],
)
def test_score_changes_only_for_a_judge_after_a_round_of_their_tournament(
    url: str,
    detail: str,
) -> None:
    """There is no judge 2, and round 6 is in another tournament."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Imperial IV",
                "slug": "ic",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 2},
        )
        response = client.put(url, json={"score": 8})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == detail
