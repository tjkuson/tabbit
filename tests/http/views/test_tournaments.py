import http

import pytest

from tabbit.testing import http_client


def test_slug_belongs_to_one_tournament() -> None:
    """A taken slug is refused, and still leads to the first tournament."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        response = client.post("/", data={"name": "Oxford IV", "slug": "iv"})
        tournament = client.get("/tournaments/iv")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert 'Another tournament already has the slug "iv"' in response.text
    assert "Manchester IV" in tournament.text


def test_next_step_follows_the_tournament() -> None:
    """A tournament's page leads to whatever has to be done next."""
    with http_client() as client:
        new = client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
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
        with_teams = client.get("/tournaments/iv")
        client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40"})
        with_rooms = client.get("/tournaments/iv")
        with_round = client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds/1/draw")
        with_draw = client.get("/tournaments/iv")

    assert "Add the teams" in new.text
    assert "Add the rooms" in with_teams.text
    assert "Add the first round" in with_rooms.text
    assert "Draw Round 1" in with_round.text
    assert "Enter the ballots for Round 1" in with_draw.text


@pytest.mark.parametrize(
    "path",
    [
        "/tournaments/zagrebopen",
        "/tournaments/iv/teams/1",
        "/tournaments/iv/rooms/1",
        "/tournaments/iv/rounds/1",
        "/tournaments/iv/debates/1/ballot",
    ],
)
def test_missing_resource_has_no_page(path: str) -> None:
    """A tournament, or part of one, that was never added is not found."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        response = client.get(path)

    assert response.status_code == http.HTTPStatus.NOT_FOUND
