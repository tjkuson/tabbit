import http

import pytest

from tabbit.testing import http_client


def test_slug_belongs_to_one_tournament() -> None:
    """A taken slug is refused, and still leads to the first tournament."""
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
            "/",
            data={
                "name": "Oxford IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        tournament = client.get("/tournaments/iv")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert 'Another tournament already has the slug "iv"' in response.text
    assert "Manchester IV" in tournament.text


def test_tournament_starts_with_its_rounds() -> None:
    """Availability for the whole tournament can be planned before it begins."""
    with http_client() as client:
        tournament = client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 5,
                "format": "british_parliamentary",
            },
        )
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert tournament.status_code == http.HTTPStatus.OK
    assert [round_["name"] for round_ in rounds] == [
        "Round 1",
        "Round 2",
        "Round 3",
        "Round 4",
        "Round 5",
    ]


def test_next_step_follows_the_tournament() -> None:
    """A tournament's page leads to whatever has to be done next."""
    with http_client() as client:
        new = client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post(
                "/tournaments/iv/teams",
                data={
                    "name": team,
                    "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                    "institution_ids": ["none", "none"],
                },
            )
        with_teams = client.get("/tournaments/iv")
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40"})
        with_rooms = client.get("/tournaments/iv")
        client.post("/tournaments/iv/rounds/1/draw")
        with_draw = client.get("/tournaments/iv")

    assert "Add the teams" in new.text
    assert "Add the rooms" in with_teams.text
    assert "Draw Round 1" in with_rooms.text
    assert "Enter the results for Round 1" in with_draw.text


@pytest.mark.parametrize(
    "path",
    [
        "/tournaments/zagrebopen",
        "/tournaments/iv/teams/1",
        "/tournaments/iv/rooms/1",
        "/tournaments/iv/rounds/2",
        "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
    ],
)
def test_missing_resource_has_no_page(path: str) -> None:
    """A tournament, or part of one, that was never added is not found."""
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
        response = client.get(path)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
