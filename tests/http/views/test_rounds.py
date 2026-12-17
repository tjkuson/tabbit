import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, count: int) -> None:
    """Add a tournament with this many teams, and two rooms."""
    client.post("/", data={"name": "Manchester IV", "slug": "iv"})
    client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
    for number in range(count):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": f"Team {number}",
                "first_speaker": "Alan Turing",
                "first_institution_id": "none",
                "second_speaker": "Emmeline Pankhurst",
                "second_institution_id": "none",
            },
        )


@pytest.mark.parametrize(
    ("teams", "advice"),
    [(2, "Add 2 teams"), (5, "Add 3 teams or remove 1")],
)
def test_teams_have_to_fill_every_debate(teams: int, advice: str) -> None:
    """A round with too few or too many teams says how many to add or remove."""
    with http_client() as client:
        _add_teams(client, teams)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        refused = client.post("/tournaments/iv/rounds/1/draw")
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert advice in response.text


def test_earlier_round_has_to_be_finished() -> None:
    """A round cannot be drawn early, and says what an earlier round still needs."""
    with http_client() as client:
        _add_teams(client, 4)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        refused = client.post("/tournaments/iv/rounds/2/draw")
        before_draw = client.get("/tournaments/iv/rounds/2")
        client.post("/tournaments/iv/rounds/1/draw")
        after_draw = client.get("/tournaments/iv/rounds/2")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Draw Round 1" in before_draw.text
    assert "Enter its 1 missing ballot" in after_draw.text


def test_drawn_round_leads_to_its_ballots() -> None:
    """Drawing a round shows a link to every debate's ballot."""
    with http_client() as client:
        _add_teams(client, 8)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        response = client.post("/tournaments/iv/rounds/1/draw")

    assert "/tournaments/iv/debates/1/ballot" in response.text
    assert "/tournaments/iv/debates/2/ballot" in response.text


def test_drawing_twice_keeps_the_first_draw() -> None:
    """Pressing the button to draw twice shows the draw that was made first."""
    with http_client() as client:
        _add_teams(client, 8)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        first = client.post("/tournaments/iv/rounds/1/draw")
        second = client.post("/tournaments/iv/rounds/1/draw")

    assert "Enter ballot" in first.text
    assert second.text == first.text


def test_old_page_cannot_delete_a_newer_draw() -> None:
    """Deleting a draw is refused if the round has been drawn again since."""
    with http_client() as client:
        _add_teams(client, 4)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds/1/draw")
        client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debate_ids": [1]},
        )
        client.post("/tournaments/iv/rounds/1/draw")
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debate_ids": [1]},
        )
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "/tournaments/iv/debates/2/ballot" in response.text


def test_old_page_cannot_delete_a_drawn_round() -> None:
    """Deleting a round is refused if it has been drawn since."""
    with http_client() as client:
        _add_teams(client, 4)
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds/1/draw")
        refused = client.post("/tournaments/iv/rounds/1/delete")
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "/tournaments/iv/debates/1/ballot" in response.text


def test_deleting_a_round_warns_about_its_motions() -> None:
    """The page says how many motions would go with the round, if it has any."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        client.post(
            "/api/v1/motions",
            json={"round_id": 1, "text": "This house would abolish the monarchy"},
        )
        with_motion = client.get("/tournaments/iv/rounds/1")
        without_motion = client.get("/tournaments/iv/rounds/2")

    assert "This also deletes 1 motion" in with_motion.text
    assert "You can add the round again later" in without_motion.text


def test_sending_the_round_form_twice_adds_one_round() -> None:
    """Pressing the button to add Round 1 twice does not add Round 2."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        response = client.post("/tournaments/iv/rounds", data={"sequence": 1})

    assert "Add Round 2" in response.text


def test_round_cannot_be_added_before_a_drawn_one() -> None:
    """Adding a round from an older page says that nothing was changed."""
    with http_client() as client:
        _add_teams(client, 4)
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        client.post("/tournaments/iv/rounds/1/draw")
        tournament = client.get("/tournaments/iv")
        response = client.post("/tournaments/iv/rounds", data={"sequence": 1})

    assert "Add Round 3" in tournament.text
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was changed" in response.text


def test_deleted_round_can_be_added_again() -> None:
    """The gap that a round leaves is offered first."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        response = client.post("/tournaments/iv/rounds/1/delete")

    assert "/tournaments/iv/rounds/1" not in response.text
    assert "Add Round 1" in response.text


def test_round_is_only_listed_in_its_own_tournament() -> None:
    """Another tournament still starts from Round 1."""
    with http_client() as client:
        client.post("/", data={"name": "Manchester IV", "slug": "iv"})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        response = client.post("/", data={"name": "Zagreb Open", "slug": "zagrebopen"})

    assert "Add Round 1" in response.text
