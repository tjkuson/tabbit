import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _prepare_ballot(
    client: TestClient,
) -> dict[str, dict[str, list[dict[str, int]]]]:
    """Draw a round with one debate, and return a valid ballot to save for it.

    The IDs of the tournament, round and debate are all 1.
    """
    client.post(
        "/api/v1/tournaments/create",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id in range(1, 5):
        client.post(
            "/api/v1/team/create",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
        for name in ("Alan", "Emmeline"):
            client.post(
                "/api/v1/speaker/create",
                json={"name": name, "team_id": team_id},
            )
    client.post(
        "/api/v1/round/create",
        json={"name": "Round 1", "sequence": 1, "status": "draft", "tournament_id": 1},
    )
    team_ids = client.post("/api/v1/round/1/draw").json()[0]["team_ids"]
    speaker_ids = {1: (1, 2), 2: (3, 4), 3: (5, 6), 4: (7, 8)}
    speakers = {
        position: speaker_ids[team_id] for position, team_id in team_ids.items()
    }
    return {
        "speeches": {
            "opening_government": [
                {"speaker_id": speakers["opening_government"][0], "points": 75},
                {"speaker_id": speakers["opening_government"][1], "points": 76},
            ],
            "opening_opposition": [
                {"speaker_id": speakers["opening_opposition"][0], "points": 80},
                {"speaker_id": speakers["opening_opposition"][1], "points": 79},
            ],
            "closing_government": [
                {"speaker_id": speakers["closing_government"][0], "points": 71},
                {"speaker_id": speakers["closing_government"][1], "points": 72},
            ],
            "closing_opposition": [
                {"speaker_id": speakers["closing_opposition"][0], "points": 77},
                {"speaker_id": speakers["closing_opposition"][1], "points": 77},
            ],
        },
    }


def test_ballot_is_saved() -> None:
    """A saved ballot has the same speeches, in the same order."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        ballot["speeches"]["opening_government"].reverse()
        response = client.put("/api/v1/debate/1/ballot", json=ballot)
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == ballot


def test_correction_replaces_ballot() -> None:
    """Saving a second ballot for a debate replaces the first."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        first = client.put("/api/v1/debate/1/ballot", json=ballot)
        ballot["speeches"]["opening_government"][0]["points"] = 85
        second = client.put("/api/v1/debate/1/ballot", json=ballot)
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert first.status_code == http.HTTPStatus.CREATED
    assert second.status_code == http.HTTPStatus.NO_CONTENT
    assert saved == ballot


def test_rejected_correction_keeps_ballot() -> None:
    """A correction that names another team's speaker changes nothing."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        client.put("/api/v1/debate/1/ballot", json=ballot)
        other_speaker = ballot["speeches"]["closing_opposition"][1]["speaker_id"]
        correction = {
            "speeches": ballot["speeches"]
            | {
                "opening_government": [
                    {"speaker_id": other_speaker, "points": 60},
                    {"speaker_id": other_speaker, "points": 60},
                ],
            },
        }
        response = client.put("/api/v1/debate/1/ballot", json=correction)
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}
    assert saved == ballot


def test_speaker_can_give_both_speeches() -> None:
    """One speaker can speak twice when their partner is missing."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        first, second = ballot["speeches"]["opening_government"]
        second["speaker_id"] = first["speaker_id"]
        response = client.put("/api/v1/debate/1/ballot", json=ballot)
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved == ballot


def test_invalid_speech_is_rejected() -> None:
    """The error says which speech breaks the rules, and nothing is saved."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        ballot["speeches"]["closing_government"][1]["points"] = 101
        response = client.put("/api/v1/debate/1/ballot", json=ballot)
        missing = client.get("/api/v1/debate/1/ballot")

    [error] = response.json()["detail"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "speeches", "closing_government", 1]
    assert "Points must be a whole number from 50 to 100." in error["msg"]
    assert missing.status_code == http.HTTPStatus.NOT_FOUND


def test_tied_ballot_is_rejected() -> None:
    """A ballot is rejected if two teams have the same total points."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        ballot["speeches"]["opening_government"][0]["points"] = 78
        response = client.put("/api/v1/debate/1/ballot", json=ballot)

    [error] = response.json()["detail"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Two teams cannot have the same total points." in error["msg"]


def test_each_team_gives_two_speeches() -> None:
    """A ballot with one of a team's speeches missing is rejected."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        ballot["speeches"]["opening_government"].pop()
        response = client.put("/api/v1/debate/1/ballot", json=ballot)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


def test_missing_debate_cannot_have_a_ballot() -> None:
    """Saving a ballot for a debate that does not exist returns 404."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        response = client.put("/api/v1/debate/2/ballot", json=ballot)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Debate not found."}


@pytest.mark.parametrize("debate_id", [1, 2])
def test_missing_ballot_is_not_found(debate_id: int) -> None:
    """Getting a ballot returns 404 if the debate has none or does not exist."""
    with http_client() as client:
        _prepare_ballot(client)
        response = client.get(f"/api/v1/debate/{debate_id}/ballot")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json() == {"detail": "Ballot not found."}


def test_speaker_on_a_ballot_cannot_be_deleted() -> None:
    """Deleting the speaker would remove their speeches from the ballot."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        client.put("/api/v1/debate/1/ballot", json=ballot)
        response = client.delete("/api/v1/speaker/1")
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert saved == ballot


def test_draw_with_a_ballot_cannot_be_deleted() -> None:
    """Deleting the draw would also delete the ballot."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        client.put("/api/v1/debate/1/ballot", json=ballot)
        response = client.delete("/api/v1/round/1/draw")
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round has ballots."}
    assert saved == ballot


def test_round_with_a_ballot_cannot_be_deleted() -> None:
    """Deleting the round would also delete the ballot."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        client.put("/api/v1/debate/1/ballot", json=ballot)
        response = client.delete("/api/v1/round/1")
        saved = client.get("/api/v1/debate/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "The round has ballots."}
    assert saved == ballot


def test_draw_with_one_ballot_is_kept_whole() -> None:
    """If one debate has a ballot, none of the round's debates are deleted."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments/create",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
        for team_id in range(1, 9):
            client.post(
                "/api/v1/team/create",
                json={"name": f"Team {team_id}", "tournament_id": 1},
            )
            client.post(
                "/api/v1/speaker/create",
                json={"name": "Alan", "team_id": team_id},
            )
        client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "sequence": 1,
                "status": "draft",
                "tournament_id": 1,
            },
        )
        draw = client.post("/api/v1/round/1/draw").json()
        saved = client.put(
            "/api/v1/debate/1/ballot",
            json={
                "speeches": {
                    position: [
                        {"speaker_id": team_id, "points": 70 + team_id},
                        {"speaker_id": team_id, "points": 70},
                    ]
                    for position, team_id in draw[0]["team_ids"].items()
                },
            },
        )
        deleted = client.delete("/api/v1/round/1/draw")
        debates = client.get("/api/v1/debate/").json()

    assert saved.status_code == http.HTTPStatus.CREATED
    assert deleted.status_code == http.HTTPStatus.CONFLICT
    assert debates == draw


def test_tournament_with_a_ballot_can_be_deleted() -> None:
    """A ballot does not stop its tournament from being deleted."""
    with http_client() as client:
        ballot = _prepare_ballot(client)
        saved = client.put("/api/v1/debate/1/ballot", json=ballot)
        response = client.delete("/api/v1/tournaments/1")
        missing = client.get("/api/v1/debate/1/ballot")

    assert saved.status_code == http.HTTPStatus.CREATED
    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert missing.status_code == http.HTTPStatus.NOT_FOUND
