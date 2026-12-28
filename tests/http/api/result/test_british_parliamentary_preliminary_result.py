import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _prepare_speeches(
    client: TestClient,
) -> dict[str, list[dict[str, int]]]:
    """Draw a round with one debate, and return the speeches of a valid result."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "format": "british_parliamentary",
        },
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


def test_result_is_saved() -> None:
    """A saved result has the same speeches, in the same order."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["opening_government"].reverse()
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved["speeches"] == speeches


def test_debate_says_how_each_team_did() -> None:
    with http_client() as client:
        speeches = _prepare_speeches(client)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        ).raise_for_status()
        debate = client.get("/api/v1/debates/1").json()

    [winner] = [
        result
        for result in debate["team_results"]
        if result["team_id"] == debate["team_ids"]["opening_opposition"]
    ]
    assert winner == {
        "type": "british_parliamentary_preliminary",
        "team_id": debate["team_ids"]["opening_opposition"],
        "rank": 1,
        "team_points": 3,
        "speaker_points": 159,
    }


def test_correction_replaces_result() -> None:
    """A result is corrected by changing what was saved and sending it back."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "speeches": speeches,
        }
        client.put("/api/v1/debates/1/result", json=first)
        correction = client.get("/api/v1/debates/1/result").json()
        correction["speeches"]["opening_government"][0]["points"] = 85
        response = client.put("/api/v1/debates/1/result", json=correction)
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.OK
    assert response.json() == correction | {"revision": 2}
    assert saved == response.json()


def test_correction_is_not_undone_by_an_older_one() -> None:
    """A correction is refused if the result has been corrected in the meantime."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "speeches": speeches,
        }
        client.put("/api/v1/debates/1/result", json=first)
        correction = client.get("/api/v1/debates/1/result").json()
        correction["speeches"]["opening_government"][0]["points"] = 85
        client.put("/api/v1/debates/1/result", json=correction)
        before = client.get("/api/v1/debates/1/result").json()
        correction["speeches"]["opening_government"][0]["points"] = 90
        response = client.put("/api/v1/debates/1/result", json=correction)
        after = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"
    assert after == before


def test_deleted_result_can_be_entered_again() -> None:
    """The debate keeps its revision, so a correction to what was deleted is refused."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        result = {"type": "british_parliamentary_preliminary", "speeches": speeches}
        client.put("/api/v1/debates/1/result", json=result | {"revision": 0})
        deleted = client.delete("/api/v1/debates/1/result", params={"revision": 1})
        correction = client.put(
            "/api/v1/debates/1/result",
            json=result | {"revision": 1},
        )
        revision = client.get("/api/v1/debates/1").json()["revision"]
        entered = client.put(
            "/api/v1/debates/1/result",
            json=result | {"revision": revision},
        )

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert correction.status_code == http.HTTPStatus.CONFLICT
    assert correction.json()["type"] == "/problems/debate-changed"
    assert entered.status_code == http.HTTPStatus.CREATED


def test_result_is_not_deleted_if_it_has_been_corrected() -> None:
    """Whoever asks for that has not seen the correction."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        result = {"type": "british_parliamentary_preliminary", "speeches": speeches}
        client.put("/api/v1/debates/1/result", json=result | {"revision": 0})
        speeches["opening_government"][0]["points"] = 85
        client.put("/api/v1/debates/1/result", json=result | {"revision": 1})
        response = client.delete("/api/v1/debates/1/result", params={"revision": 1})
        kept = client.get("/api/v1/debates/1/result")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"
    assert kept.json()["speeches"] == speeches


def test_rejected_correction_keeps_result() -> None:
    """A correction that names another team's speaker changes nothing."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first = {
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "speeches": speeches,
        }
        client.put("/api/v1/debates/1/result", json=first)
        before = client.get("/api/v1/debates/1/result").json()
        other_speaker = speeches["closing_opposition"][1]["speaker_id"]
        speeches["opening_government"][0]["speaker_id"] = other_speaker
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": before["revision"],
                "speeches": speeches,
            },
        )
        after = client.get("/api/v1/debates/1/result").json()

    assert response.json()["type"] == "/problems/speaker-not-on-team"
    assert after == before


def test_speaker_can_give_both_speeches() -> None:
    """One speaker can speak twice when their partner is missing."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        first, second = speeches["opening_government"]
        second["speaker_id"] = first["speaker_id"]
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CREATED
    assert saved["speeches"] == speeches


def test_invalid_speech_is_rejected() -> None:
    """The error says which speech breaks the rules, and nothing is saved."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["closing_government"][1]["points"] = 101
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        missing = client.get("/api/v1/debates/1/result")

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == [
        "body",
        "british_parliamentary_preliminary",
        "speeches",
        "closing_government",
        1,
        "points",
    ]
    assert error["msg"] == "Input should be less than or equal to 100"
    assert missing.status_code == http.HTTPStatus.NOT_FOUND


def test_tied_result_is_rejected() -> None:
    """A result is refused if two teams have the same total points."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        speeches["opening_government"][0]["points"] = 78
        response = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Two teams cannot have the same total points." in error["msg"]


def test_missing_debate_cannot_have_a_result() -> None:
    """Saving a result for a debate that does not exist returns 404."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        response = client.put(
            "/api/v1/debates/2/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Debate not found."


def test_debate_starts_without_a_result() -> None:
    """There is no result to find or delete until one is saved."""
    with http_client() as client:
        _prepare_speeches(client)
        response = client.get("/api/v1/debates/1/result")
        deleted = client.delete("/api/v1/debates/1/result", params={"revision": 0})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == "Result not found."
    assert deleted.status_code == http.HTTPStatus.NOT_FOUND


def test_speaker_on_a_result_cannot_be_deleted() -> None:
    """Deleting the speaker would remove their speeches from the result."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        response = client.delete("/api/v1/speakers/1")
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.json()["type"] == "/problems/speaker-has-spoken"
    assert saved["speeches"] == speeches


def test_draw_with_a_result_cannot_be_deleted() -> None:
    """Deleting the draw would also delete the result."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        response = client.delete("/api/v1/rounds/1/draw")
        saved = client.get("/api/v1/debates/1/result").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/round-has-results"
    assert saved["speeches"] == speeches


def test_tournament_with_a_result_can_be_deleted() -> None:
    """A result does not stop its tournament from being deleted."""
    with http_client() as client:
        speeches = _prepare_speeches(client)
        saved = client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 0,
                "speeches": speeches,
            },
        )
        response = client.delete("/api/v1/tournaments/1")
        missing = client.get("/api/v1/debates/1/result")

    assert saved.status_code == http.HTTPStatus.CREATED
    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert missing.status_code == http.HTTPStatus.NOT_FOUND
