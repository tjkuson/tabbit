import http

from tabbit.testing import http_client

NONEXISTENT_ID = 99999


def test_api_team_create_invalid_tournament_id() -> None:
    """Creating a team with non-existent tournament_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/team/create",
            json={
                "name": "Test Team",
                "abbreviation": "TT",
                "tournament_id": NONEXISTENT_ID,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_api_speaker_create_invalid_team_id() -> None:
    """Creating a speaker with non-existent team_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/speaker/create",
            json={
                "name": "Test Speaker",
                "team_id": NONEXISTENT_ID,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_api_judge_create_invalid_tournament_id() -> None:
    """Creating a judge with non-existent tournament_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/judge/create",
            json={
                "name": "Test Judge",
                "tournament_id": NONEXISTENT_ID,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_api_round_create_invalid_tournament_id() -> None:
    """Creating a round with non-existent tournament_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/round/create",
            json={
                "name": "Round 1",
                "abbreviation": "R1",
                "sequence": 1,
                "status": "draft",
                "tournament_id": NONEXISTENT_ID,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_api_motion_create_invalid_round_id() -> None:
    """Creating a motion with non-existent round_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/motion/create",
            json={
                "text": "This house would test its software",
                "infoslide": None,
                "round_id": NONEXISTENT_ID,
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}


def test_api_tag_create_invalid_tournament_id() -> None:
    """Creating a tag with non-existent tournament_id returns 409 Conflict."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tag/create",
            json={
                "name": "Test Tag",
                "tournament_id": NONEXISTENT_ID,
            },
        )
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json() == {"detail": "A related resource is missing or in use"}
