import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judge_and_rounds(client: TestClient) -> None:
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
        missed = client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        saved = client.get("/api/v1/rounds/1/availability").json()
        other = client.get("/api/v1/rounds/2/availability").json()

    assert missed.status_code == http.HTTPStatus.OK
    assert missed.json() == {
        "teams": [],
        "judges": [{"judge_id": 1, "availability": "unavailable"}],
        "rooms": [],
    }
    assert saved == missed.json()
    assert other["judges"] == [{"judge_id": 1, "availability": "available"}]


def test_judge_can_come_back_for_one_round() -> None:
    """They still miss the other, and saying twice that they miss it is harmless."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        repeated = client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 1, "is_available": True}]},
        )
        returned = client.get("/api/v1/rounds/1/availability").json()["judges"]
        missed = client.get("/api/v1/rounds/2/availability").json()["judges"]

    assert repeated.status_code == http.HTTPStatus.OK
    assert returned == [{"judge_id": 1, "availability": "available"}]
    assert missed == [{"judge_id": 1, "availability": "unavailable"}]


def test_round_starts_with_the_judges_of_the_one_before() -> None:
    """A judge who has gone home does not come back when a round is added."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 1, "is_available": False}]},
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        judges = client.get("/api/v1/rounds/3/availability").json()["judges"]

    assert judges == [{"judge_id": 1, "availability": "unavailable"}]


@pytest.mark.parametrize(
    ("collection", "id_field"),
    [
        pytest.param("teams", "team_id", id="team"),
        pytest.param("judges", "judge_id", id="judge"),
        pytest.param("rooms", "room_id", id="room"),
    ],
)
def test_round_is_only_for_its_own_tournament(collection: str, id_field: str) -> None:
    """Tournament 2 has a team, a judge, and a room, which each have ID 2."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zg",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        for tournament_id in (1, 2):
            client.post(
                "/api/v1/teams",
                json={"name": "Zagreb A", "tournament_id": tournament_id},
            )
            client.post(
                "/api/v1/rooms",
                json={"name": "Room 3.204", "tournament_id": tournament_id},
            )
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
        response = client.patch(
            "/api/v1/rounds/1/availability",
            json={collection: [{id_field: 2, "is_available": False}]},
        )
        availability = client.get("/api/v1/rounds/1/availability").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == f"/problems/{collection}-not-found"
    assert response.json()[f"{id_field}s"] == [2]
    assert [entry[id_field] for entry in availability[collection]] == [1]


def test_availability_can_only_change_one_way() -> None:
    """A request that says both that a judge is and is not available is a mistake."""
    with http_client() as client:
        _add_judge_and_rounds(client)
        response = client.patch(
            "/api/v1/rounds/1/availability",
            json={
                "judges": [
                    {"judge_id": 1, "is_available": False},
                    {"judge_id": 1, "is_available": True},
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


@pytest.mark.parametrize("method", [http.HTTPMethod.GET, http.HTTPMethod.PATCH])
def test_missing_round_has_no_availability(method: http.HTTPMethod) -> None:
    """Nothing has been added, so there is no round 1."""
    with http_client() as client:
        response = client.request(method, "/api/v1/rounds/1/availability", json={})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Round not found."
