import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *teams: str) -> None:
    """Add a tournament with these teams. Team 1 has speakers 1 and 2, and so on."""
    client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
    for team in teams:
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "first_speaker": "Alan Turing",
                "first_institution_id": "none",
                "second_speaker": "Emmeline Pankhurst",
                "second_institution_id": "none",
            },
        )


def test_refused_team_stays_in_the_form() -> None:
    """A team whose name is taken can be corrected without typing it all again."""
    with http_client() as client:
        _add_teams(client, "Manchester A")
        response = client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Manchester A",
                "first_speaker": "Ada Lovelace",
                "first_institution_id": "none",
                "second_speaker": "Marie Stopes",
                "second_institution_id": "none",
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a team called "Manchester A"' in response.text
    assert 'name="first_speaker" value="Ada Lovelace"' in response.text


def test_speakers_can_be_from_different_institutions() -> None:
    """Each speaker's own institution is saved, and it can be corrected later."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        client.post("/tournaments/iv/institutions", data={"names": "Oxford\nZagreb"})
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Composite A",
                "first_speaker": "Ada Lovelace",
                "first_institution_id": 1,
                "second_speaker": "Nikola Tesla",
                "second_institution_id": 2,
            },
        )
        before = client.get("/api/v1/speakers").json()
        client.post(
            "/tournaments/iv/teams/1/speakers/2",
            data={"name": "Nikola Tesla", "institution_id": "none"},
        )
        after = client.get("/api/v1/speakers").json()

    assert [speaker["institution_id"] for speaker in before] == [1, 2]
    assert [speaker["institution_id"] for speaker in after] == [1, None]


def test_institution_has_to_be_chosen() -> None:
    """Forgetting it is refused, because that would hide the speakers' conflicts."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
        team = {
            "name": "Manchester A",
            "first_speaker": "Alan Turing",
            "first_institution_id": "none",
            "second_speaker": "Emmeline Pankhurst",
        }
        forgotten = client.post(
            "/tournaments/iv/teams",
            data=team | {"second_institution_id": ""},
        )
        chosen = client.post(
            "/tournaments/iv/teams",
            data=team | {"second_institution_id": "none"},
        )

    assert forgotten.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Manchester A" in chosen.text


def test_team_is_renamed() -> None:
    """A team's page shows its new name after it is renamed."""
    with http_client() as client:
        _add_teams(client, "Manchester A")
        response = client.post("/tournaments/iv/teams/1", data={"name": "Manchester B"})

    assert "Manchester B" in response.text
    assert "Manchester A" not in response.text


def test_team_cannot_take_another_teams_name() -> None:
    """Renaming a team to a taken name is refused, and leaves it as it was."""
    with http_client() as client:
        _add_teams(client, "Manchester A", "Oxford A")
        response = client.post("/tournaments/iv/teams/1", data={"name": "Oxford A"})
        teams = client.get("/tournaments/iv/teams")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a team called "Oxford A"' in response.text
    assert "Manchester A" in teams.text


def test_speakers_can_be_replaced() -> None:
    """A team's speakers can be added, renamed, and deleted."""
    with http_client() as client:
        _add_teams(client, "Manchester A")
        client.post(
            "/tournaments/iv/teams/1/speakers",
            data={"name": "Ada Lovelace", "institution_id": "none"},
        )
        client.post(
            "/tournaments/iv/teams/1/speakers/2",
            data={"name": "Marie Stopes", "institution_id": "none"},
        )
        client.post("/tournaments/iv/teams/1/speakers/1/delete")
        response = client.get("/tournaments/iv/teams")

    assert "Marie Stopes, Ada Lovelace" in response.text


def test_speaker_is_only_found_on_their_own_team() -> None:
    """A speaker cannot be changed through another team's page."""
    with http_client() as client:
        _add_teams(client, "Manchester A", "Oxford A")
        response = client.post("/tournaments/iv/teams/1/speakers/3/delete")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_team_is_deleted() -> None:
    """Deleting a team that has not been drawn removes it from the list."""
    with http_client() as client:
        _add_teams(client, "Manchester A", "Oxford A")
        response = client.post("/tournaments/iv/teams/1/delete")

    assert response.url.path == "/tournaments/iv/teams"
    assert "Manchester A" not in response.text
    assert "Oxford A" in response.text


def test_drawn_team_is_kept() -> None:
    """A team in a draw cannot be deleted, even from a page opened before the draw."""
    with http_client() as client:
        _add_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40"})
        client.post("/tournaments/iv/rounds/1/draw")
        response = client.post("/tournaments/iv/teams/1/delete")
        team = client.get("/tournaments/iv/teams/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed" in response.text
    assert "Delete Manchester A" not in team.text


def test_team_is_only_listed_in_its_own_tournament() -> None:
    """Another tournament does not list the team."""
    with http_client() as client:
        _add_teams(client, "Manchester A")
        client.post(
            "/",
            data={"name": "Zagreb Open", "slug": "zagrebopen", "rounds": 1},
        )
        response = client.get("/tournaments/zagrebopen/teams")

    assert "Manchester A" not in response.text
