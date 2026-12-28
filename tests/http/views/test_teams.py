import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *teams: str) -> None:
    """Add a tournament with these teams. Team 1 has speakers 1 and 2, and so on."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    for team in teams:
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none", "none"],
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
                "speaker_names": ["Ada Lovelace", "Mary Somerville"],
                "institution_ids": ["none", "none"],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert 'There is already a team called "Manchester A"' in response.text
    assert 'name="speaker_names" value="Ada Lovelace"' in response.text


def test_speakers_can_be_from_different_institutions() -> None:
    """Each speaker's own institution is saved, and it can be corrected later."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post("/tournaments/iv/institutions", data={"names": "Oxford\nZagreb"})
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Composite A",
                "speaker_names": ["Ada Lovelace", "Milka Trnina"],
                "institution_ids": [1, 2],
            },
        )
        before = client.get("/api/v1/speakers", params={"tournament_id": 1}).json()
        client.post(
            "/tournaments/iv/teams/1/speakers/2",
            data={"name": "Milka Trnina", "institution_id": "none"},
        )
        after = client.get("/api/v1/speakers", params={"tournament_id": 1}).json()

    assert [speaker["institution_id"] for speaker in before] == [1, 2]
    assert [speaker["institution_id"] for speaker in after] == [1, None]


@pytest.mark.parametrize(
    "speakers",
    [
        pytest.param(
            {
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none", ""],
            },
            id="institution not chosen",
        ),
        pytest.param(
            {
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none"],
            },
            id="institution missing",
        ),
        pytest.param(
            {"speaker_names": ["Alan Turing"], "institution_ids": ["none"]},
            id="speaker missing",
        ),
    ],
)
def test_team_needs_every_speaker_and_their_institution(
    speakers: dict[str, list[str]],
) -> None:
    """Forgetting an institution would hide the conflicts of its speaker."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.post(
            "/tournaments/iv/teams",
            data={"name": "Manchester A"} | speakers,
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


def test_team_can_be_made_a_swing_team() -> None:
    """The list of teams says which ones only make up the numbers."""
    with http_client() as client:
        _add_teams(client, "Manchester A", "Zagreb A")
        client.post("/tournaments/iv/teams/2/kind", data={"kind": "swing"})
        page = client.get("/tournaments/iv/teams")

    assert "Zagreb A</a> (swing team)" in page.text
    assert "Manchester A</a> (swing team)" not in page.text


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
            data={"name": "Mary Somerville", "institution_id": "none"},
        )
        client.post("/tournaments/iv/teams/1/speakers/1/delete")
        response = client.get("/tournaments/iv/teams")

    assert "Mary Somerville, Ada Lovelace" in response.text


def test_speaker_conflict_with_an_institution_is_recorded_and_removed() -> None:
    """The team's page lists it for the speaker who has it, until it is removed."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        client.post(
            "/tournaments/iv/institutions",
            data={"names": "Manchester\nImperial"},
        )
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": "Manchester A",
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": [1, 1],
            },
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Former member", "level": "avoid"},
        )
        recorded = client.post(
            "/tournaments/iv/teams/1/speakers/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 1},
        )
        removed = client.post(
            "/tournaments/iv/teams/1/speakers/1/conflicts/1/delete",
        )

    conflict = "Every judge from Imperial, or with a conflict with it: Former member"
    assert f"{conflict} (avoid)" in recorded.text
    assert "Remove Former member: Imperial, for Alan Turing" in recorded.text
    assert removed.status_code == http.HTTPStatus.OK
    assert conflict not in removed.text


@pytest.mark.parametrize(
    ("path", "form"),
    [
        (
            "/tournaments/iv/teams",
            {
                "name": "Oxford A",
                "speaker_names": ["Mary Somerville", "Ada Lovelace"],
                "institution_ids": ["none", 1],
            },
        ),
        (
            "/tournaments/iv/teams/1/speakers",
            {"name": "Mary Somerville", "institution_id": 1},
        ),
        (
            "/tournaments/iv/teams/1/speakers/1",
            {"name": "Mary Somerville", "institution_id": 1},
        ),
        (
            "/tournaments/iv/teams/1/speakers/1/institution-conflicts",
            {"institution_id": 1, "kind_id": 1},
        ),
    ],
)
def test_team_form_cannot_choose_an_institution_that_is_gone(
    path: str,
    form: dict[str, str | int],
) -> None:
    """Choosing one that was deleted after the page was opened saves nothing."""
    with http_client() as client:
        _add_teams(client, "Manchester A")
        response = client.post(path, data=form)
        teams = client.get("/tournaments/iv/teams")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed" in response.text
    assert "Mary Somerville" not in teams.text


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
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.get("/tournaments/zagrebopen/teams")

    assert "Manchester A" not in response.text
