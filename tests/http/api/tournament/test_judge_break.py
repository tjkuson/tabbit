import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_judges(client: TestClient) -> None:
    """Add a tournament with two judges, of whom only judge 1 breaks."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for name in ("Ada Lovelace", "Emmeline Pankhurst"):
        client.post(
            "/api/v1/judges",
            json={
                "name": name,
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
    client.put(
        "/api/v1/tournaments/1/judge-break",
        json={"judge_ids": [1]},
    ).raise_for_status()


def _draw_the_final(client: TestClient) -> None:
    """Draw an elimination round, which is round 1 and has debate 1."""
    for team_id in (1, 2, 3, 4):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 4,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
    )
    client.post(
        "/api/v1/rounds",
        json={
            "name": "Final",
            "sequence": 1,
            "tournament_id": 1,
            "kind": "elimination",
        },
    )
    client.patch("/api/v1/break-categories/1", json={"round_ids": [1]})
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def test_judge_break_replaces_the_one_before() -> None:
    """A judge who is left out no longer breaks."""
    with http_client() as client:
        _add_judges(client)
        response = client.put(
            "/api/v1/tournaments/1/judge-break",
            json={"judge_ids": [2]},
        )
        saved = client.get("/api/v1/tournaments/1/judge-break").json()

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == {"judge_ids": [2]}
    assert saved == response.json()


def test_judge_of_another_tournament_cannot_break() -> None:
    """The refusal names the judge, and the break stays as it was."""
    with http_client() as client:
        _add_judges(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "open",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post(
            "/api/v1/judges",
            json={
                "name": "Rosalind Franklin",
                "tournament_id": 2,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        response = client.put(
            "/api/v1/tournaments/1/judge-break",
            json={"judge_ids": [2, 3]},
        )
        saved = client.get("/api/v1/tournaments/1/judge-break").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-not-found"
    assert response.json()["judge_ids"] == [3]
    assert saved == {"judge_ids": [1]}


def test_any_judge_can_judge_an_elimination_debate_without_a_judge_break() -> None:
    """A tournament whose judge break has nobody in it does not hold judges back."""
    with http_client() as client:
        _add_judges(client)
        client.put("/api/v1/tournaments/1/judge-break", json={"judge_ids": []})
        _draw_the_final(client)
        chair = {"type": "seat", "debate_id": 1, "role": "chair"}
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": chair,
                    },
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.OK


def test_judge_who_does_not_break_cannot_judge_an_elimination_debate() -> None:
    """The refusal is the one for any judge who is not available for the round."""
    with http_client() as client:
        _add_judges(client)
        _draw_the_final(client)
        available = client.get("/api/v1/rounds/1/availability").json()["judges"]
        chair = {"type": "seat", "debate_id": 1, "role": "chair"}
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": chair,
                    },
                ],
            },
        )

    assert available == [
        {"judge_id": 1, "availability": "available"},
        {"judge_id": 2, "availability": "not_in_judge_break"},
    ]
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-unavailable"
    assert response.json()["judge_ids"] == [2]


@pytest.mark.parametrize(
    ("method", "body"),
    [(http.HTTPMethod.GET, None), (http.HTTPMethod.PUT, {"judge_ids": []})],
)
def test_missing_tournament_has_no_judge_break(
    method: http.HTTPMethod,
    body: dict[str, list[int]] | None,
) -> None:
    """The judge break of a tournament that does not exist cannot be read or set."""
    with http_client() as client:
        response = client.request(
            method,
            "/api/v1/tournaments/1/judge-break",
            json=body,
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Tournament not found."
