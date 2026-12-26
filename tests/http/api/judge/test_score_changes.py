import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge_and_rounds(client: TestClient) -> None:
    """Add a judge with a base score of 5, and five rounds.

    Rounds 1 to 3 are preliminary. Round 4 is the semi-final and round 5 the final.
    """
    client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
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


def test_score_changes_from_the_round_after() -> None:
    """A judge has their base score up to the round, and the new score in later ones."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        changed = client.put("/api/v1/judges/1/score-changes/2", json={"score": 8})
        scores = [
            client.get(f"/api/v1/rounds/{round_id}/judges").json()[0]["score"]
            for round_id in (1, 2, 3, 4, 5)
        ]

    assert changed.status_code == http.HTTPStatus.CREATED
    assert scores == [5, 5, 8, 8, 8]


def test_score_lasts_until_the_next_change() -> None:
    """Changes are listed in the order of their rounds, and one can be replaced."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/2", json={"score": 8})
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 3})
        replaced = client.put("/api/v1/judges/1/score-changes/2", json={"score": 9})
        changes = client.get("/api/v1/judges/1/score-changes").json()
        scores = [
            client.get(f"/api/v1/rounds/{round_id}/judges").json()[0]["score"]
            for round_id in (1, 2, 3, 4, 5)
        ]

    assert replaced.status_code == http.HTTPStatus.NO_CONTENT
    assert changes == [{"round_id": 1, "score": 3}, {"round_id": 2, "score": 9}]
    assert scores == [5, 3, 9, 9, 9]


def test_change_after_an_elimination_round_follows_every_preliminary_one() -> None:
    """The semi-final is after round 3, so the final has the score from after it."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/4", json={"score": 9})
        client.put("/api/v1/judges/1/score-changes/3", json={"score": 2})
        scores = [
            client.get(f"/api/v1/rounds/{round_id}/judges").json()[0]["score"]
            for round_id in (4, 5)
        ]

    assert scores == [2, 9]


def test_latest_scores_are_after_the_last_change_of_each_judge() -> None:
    """Judge 1's last change is after the semi-final. Judge 2 has their base score."""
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
        latest = client.get("/api/v1/tournaments/1/judge-scores").json()

    assert latest == [{"judge_id": 1, "score": 9}, {"judge_id": 2, "score": 7}]


def test_deleted_change_gives_the_score_before_it_back() -> None:
    """A change can be deleted once."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 8})
        change = client.get("/api/v1/judges/1/score-changes/1").json()
        deleted = client.delete("/api/v1/judges/1/score-changes/1")
        gone = client.get("/api/v1/judges/1/score-changes/1")
        scores = client.get("/api/v1/rounds/2/judges").json()
        repeated = client.delete("/api/v1/judges/1/score-changes/1")

    assert change == {"round_id": 1, "score": 8}
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert gone.status_code == http.HTTPStatus.NOT_FOUND
    assert scores == [{"judge_id": 1, "availability": "available", "score": 5}]
    assert repeated.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/judges/1", id="judge"),
        pytest.param("/api/v1/rounds/2", id="round"),
    ],
)
def test_score_change_goes_with_its_judge_or_its_round(url: str) -> None:
    """The judge's score changed after round 2."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/judges/1/score-changes/2", json={"score": 8})
        deleted = client.delete(url)
        score_change = client.get("/api/v1/judges/1/score-changes/2")

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert score_change.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/judges/2/score-changes", id="no-judge"),
        pytest.param("/api/v1/tournaments/3/judge-scores", id="no-tournament"),
    ],
)
def test_scores_are_not_found_without_their_judge_or_tournament(url: str) -> None:
    """There is no judge 2 or tournament 3."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        response = client.get(url)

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
        client.post("/api/v1/tournaments", json={"name": "Imperial IV", "slug": "ic"})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 2},
        )
        response = client.put(url, json={"score": 8})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == detail
