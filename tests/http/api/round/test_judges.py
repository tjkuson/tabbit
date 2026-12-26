import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge_and_rounds(client: TestClient) -> None:
    client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
    client.post(
        "/api/v1/judges",
        json={
            "name": "Emmeline Pankhurst",
            "tournament_id": 1,
            "institution_id": None,
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    for sequence in (1, 2):
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"Round {sequence}",
                "sequence": sequence,
                "tournament_id": 1,
            },
        )


def test_judge_can_miss_one_round() -> None:
    """A judge is available for every round until they are not."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/rounds/1/judges/1", json={"is_available": False})
        missed = client.get("/api/v1/rounds/1/judges").json()
        other = client.get("/api/v1/rounds/2/judges").json()

    assert missed == [{"judge_id": 1, "availability": "unavailable", "score": 8}]
    assert other == [{"judge_id": 1, "availability": "available", "score": 8}]


def test_judge_can_come_back_for_one_round() -> None:
    """They still miss the other, and saying twice that they miss it is harmless."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/rounds/1/judges/1", json={"is_available": False})
        client.put("/api/v1/rounds/2/judges/1", json={"is_available": False})
        repeated = client.put("/api/v1/rounds/2/judges/1", json={"is_available": False})
        client.put("/api/v1/rounds/1/judges/1", json={"is_available": True})
        returned = client.get("/api/v1/rounds/1/judges").json()
        missed = client.get("/api/v1/rounds/2/judges").json()

    assert repeated.status_code == http.HTTPStatus.NO_CONTENT
    assert returned == [{"judge_id": 1, "availability": "available", "score": 8}]
    assert missed == [{"judge_id": 1, "availability": "unavailable", "score": 8}]


def test_round_starts_with_the_judges_of_the_one_before() -> None:
    """A judge who has gone home does not come back when a round is added."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.put("/api/v1/rounds/2/judges/1", json={"is_available": False})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        judges = client.get("/api/v1/rounds/3/judges").json()

    assert judges == [{"judge_id": 1, "availability": "unavailable", "score": 8}]


def test_round_only_has_judges_from_its_own_tournament() -> None:
    """Another tournament's judge is not found in the round."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.post("/api/v1/tournaments", json={"name": "Zagreb Open", "slug": "zg"})
        client.post(
            "/api/v1/judges",
            json={
                "name": "Milka Trnina",
                "tournament_id": 2,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        changed = client.put("/api/v1/rounds/1/judges/2", json={"is_available": False})
        judges = client.get("/api/v1/rounds/1/judges").json()

    assert changed.status_code == http.HTTPStatus.NOT_FOUND
    assert [judge["judge_id"] for judge in judges] == [1]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        (http.HTTPMethod.GET, "/api/v1/rounds/1/judges", None),
        (http.HTTPMethod.PUT, "/api/v1/rounds/1/judges/1", {"is_available": True}),
    ],
)
def test_missing_round_has_no_judges(
    method: http.HTTPMethod,
    path: str,
    body: dict[str, bool] | None,
) -> None:
    """The judges of a round that does not exist cannot be listed or changed."""
    with http_client() as client:
        response = client.request(method, path, json=body)

    assert response.json()["detail"] == "Round not found."
    assert response.status_code == http.HTTPStatus.NOT_FOUND
