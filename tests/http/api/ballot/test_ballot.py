import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _prepare_speeches(
    client: TestClient,
) -> dict[str, list[dict[str, int]]]:
    """Draw a round with one debate, and return the speeches of a valid ballot."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id in range(1, 5):
        client.post(
            "/api/v1/teams",
            json={"name": f"Team {team_id}", "tournament_id": 1},
        )
        for name in ("Alan", "Emmeline"):
            client.post(
                "/api/v1/speakers",
                json={"name": name, "team_id": team_id, "institution_id": None},
            )
    client.post("/api/v1/rooms", json={"name": "Simon 3.40", "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    team_ids = client.post("/api/v1/rounds/1/draw").json()[0]["team_ids"]
    speaker_ids = {1: (1, 2), 2: (3, 4), 3: (5, 6), 4: (7, 8)}
    speakers = {
        position: speaker_ids[team_id] for position, team_id in team_ids.items()
    }
    return {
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
    }


def test_ballot_is_saved() -> None:
    """A saved ballot has the same speeches, in the same order."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["opening_government"].reverse()
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved["speeches"] == speeches


def test_correction_replaces_ballot() -> None:
    """A ballot is corrected by changing what was saved and sending it back."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {"type": "preliminary", "revision": 0, "speeches": speeches}
        client.put("/api/v1/debates/1/ballot", json=first)
        correction = client.get("/api/v1/debates/1/ballot").json()
        correction["speeches"]["opening_government"][0]["points"] = 85
        response = client.put("/api/v1/debates/1/ballot", json=correction)
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert saved["speeches"] == correction["speeches"]


def test_correction_is_not_undone_by_an_older_one() -> None:
    """A correction is refused if the ballot has been corrected in the meantime."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {"type": "preliminary", "revision": 0, "speeches": speeches}
        client.put("/api/v1/debates/1/ballot", json=first)
        correction = client.get("/api/v1/debates/1/ballot").json()
        correction["speeches"]["opening_government"][0]["points"] = 85
        client.put("/api/v1/debates/1/ballot", json=correction)
        before = client.get("/api/v1/debates/1/ballot").json()
        correction["speeches"]["opening_government"][0]["points"] = 90
        response = client.put("/api/v1/debates/1/ballot", json=correction)
        after = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/ballot-changed"
    assert after == before


def test_rejected_correction_keeps_ballot() -> None:
    """A correction that names another team's speaker changes nothing."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {"type": "preliminary", "revision": 0, "speeches": speeches}
        client.put("/api/v1/debates/1/ballot", json=first)
        before = client.get("/api/v1/debates/1/ballot").json()
        other_speaker = speeches["closing_opposition"][1]["speaker_id"]
        speeches["opening_government"][0]["speaker_id"] = other_speaker
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={
                "type": "preliminary",
                "revision": before["revision"],
                "speeches": speeches,
            },
        )
        after = client.get("/api/v1/debates/1/ballot").json()

    assert response.json()["type"] == "/problems/speaker-not-on-team"
    assert after == before


def test_speaker_can_give_both_speeches() -> None:
    """One speaker can speak twice when their partner is missing."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first, second = speeches["opening_government"]
        second["speaker_id"] = first["speaker_id"]
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved["speeches"] == speeches


def test_invalid_speech_is_rejected() -> None:
    """The error says which speech breaks the rules, and nothing is saved."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["closing_government"][1]["points"] = 101
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        missing = client.get("/api/v1/debates/1/ballot")

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "preliminary", "speeches", "closing_government", 1]
    assert "Points must be a whole number from 50 to 100." in error["msg"]
    assert missing.status_code == http.HTTPStatus.NOT_FOUND


def test_tied_ballot_is_rejected() -> None:
    """A ballot is refused if two teams have the same total points."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["opening_government"][0]["points"] = 78
        response = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Two teams cannot have the same total points." in error["msg"]


def test_missing_debate_cannot_have_a_ballot() -> None:
    """Saving a ballot for a debate that does not exist returns 404."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        response = client.put(
            "/api/v1/debates/2/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Debate not found."


def test_debate_starts_without_a_ballot() -> None:
    """There is no ballot to find until one is saved."""
    with http_client() as client:
        _prepare_speeches(client)
        response = client.get("/api/v1/debates/1/ballot")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Ballot not found."


def test_speaker_on_a_ballot_cannot_be_deleted() -> None:
    """Deleting the speaker would remove their speeches from the ballot."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        response = client.delete("/api/v1/speakers/1")
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.json()["type"] == "/problems/speaker-has-spoken"
    assert saved["speeches"] == speeches


def test_draw_with_a_ballot_cannot_be_deleted() -> None:
    """Deleting the draw would also delete the ballot."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        response = client.delete("/api/v1/rounds/1/draw")
        saved = client.get("/api/v1/debates/1/ballot").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-has-ballots"
    assert saved["speeches"] == speeches


def test_tournament_with_a_ballot_can_be_deleted() -> None:
    """A ballot does not stop its tournament from being deleted."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        saved = client.put(
            "/api/v1/debates/1/ballot",
            json={"type": "preliminary", "revision": 0, "speeches": speeches},
        )
        response = client.delete("/api/v1/tournaments/1")
        missing = client.get("/api/v1/debates/1/ballot")

    assert saved.status_code == http.HTTPStatus.CREATED
    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert missing.status_code == http.HTTPStatus.NOT_FOUND
