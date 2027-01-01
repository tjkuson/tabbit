import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, teams: int) -> None:
    """Add a tournament with teams of one speaker, whose ID is the team's."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada", "team_id": team_id, "institution_id": None},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})


def _draw_a_round(client: TestClient) -> None:
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _save_result(client: TestClient, *, points: dict[int, int], revision: int) -> None:
    """Give both speeches of each team in debate 1 these points, from first place."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    positions = {team_id: position for position, team_id in team_ids.items()}
    speeches = {
        position: [{"speaker_id": team_id, "points": points[team_id]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": revision,
            "ranking": [positions[team_id] for team_id in points],
            "speeches": speeches,
        },
    ).raise_for_status()


def _add_category(
    client: TestClient,
    name: str,
    *,
    sequence: int,
    multiple_breaks: str,
) -> None:
    """Add a category of four teams that every team can break in."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": name,
            "tournament_id": 1,
            "sequence": sequence,
            "size": 4,
            "multiple_breaks": multiple_breaks,
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def _draw_the_final(client: TestClient) -> None:
    """Draw an elimination round, which is round 1, with the teams of category 1."""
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


def test_break_is_the_best_contenders_from_the_best() -> None:
    """Making the same break again changes nothing."""
    break_ = {"team_ids": [2, 4, 1, 3], "ties": []}
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={2: 80, 4: 75, 1: 70, 3: 65}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        proposal = client.get("/api/v1/break-categories/1/break/proposal").json()
        made = client.put("/api/v1/break-categories/1/break", json=break_)
        made_again = client.put("/api/v1/break-categories/1/break", json=break_)
        saved = client.get("/api/v1/break-categories/1/break").json()

    assert proposal == {"type": "proposed_break", "passed_over_team_ids": []} | break_
    assert made.status_code == http.HTTPStatus.CREATED
    assert made_again.status_code == http.HTTPStatus.OK
    assert made.json() == {
        "team_ids": [2, 4, 1, 3],
        "passed_over_team_ids": [],
        "ties": [],
        "follows_standings": True,
    }
    assert saved == made.json()


def test_break_that_is_not_proposed_by_now_is_refused() -> None:
    """Whoever sent it has not seen the last result, or has the seeds wrong."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={2: 80, 4: 75, 1: 70, 3: 65}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 2, 1, 3], "ties": []},
        )
        saved = client.get("/api/v1/break-categories/1/break")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-proposal-out-of-date"
    assert response.json()["proposal"]["team_ids"] == [2, 4, 1, 3]
    assert saved.status_code == http.HTTPStatus.NOT_FOUND


def test_tab_director_chooses_between_level_teams() -> None:
    """The proposal says who is level, and then who breaks in the order chosen."""
    url = "/api/v1/break-categories/1/break/proposal"
    with http_client() as client:
        _add_teams(client, teams=5)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        undecided = client.get(url).json()
        incomplete = client.get(url, params={"order": [5, 3, 1, 2]}).json()
        proposal = client.get(url, params={"order": [5, 3, 1, 2, 4]}).json()
        refused = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [5, 3, 1, 2], "ties": [[5, 3, 1, 2]]},
        )
        made = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": proposal["team_ids"], "ties": proposal["ties"]},
        ).json()

    assert undecided == {"type": "undecided_ties", "ties": [[1, 2, 3, 4, 5]]}
    assert incomplete["type"] == "undecided_ties"
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["proposal"]["type"] == "undecided_ties"
    assert made == {
        "team_ids": [5, 3, 1, 2],
        "passed_over_team_ids": [],
        "ties": [[5, 3, 1, 2, 4]],
        "follows_standings": True,
    }


def test_break_cannot_take_a_team_from_a_later_break_that_is_drawn() -> None:
    """The later break forbids multiple breaks, and its draw cannot drop the team."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, multiple_breaks="forbidden")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4, 5, 6, 7, 8]]},
        ).raise_for_status()
        client.put(
            "/api/v1/break-categories/2/break",
            json={"team_ids": [5, 6, 7, 8], "ties": [[5, 6, 7, 8]]},
        ).raise_for_status()
        client.post(
            "/api/v1/rounds",
            json={
                "name": "ESL final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )
        client.patch("/api/v1/break-categories/2", json={"round_ids": [1]})
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        refused = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 5], "ties": [[1, 2, 3, 5, 4, 6, 7, 8]]},
        )
        reordered = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1], "ties": [[4, 3, 2, 1, 5, 6, 7, 8]]},
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/team-in-drawn-break"
    assert refused.json()["team_ids"] == [5]
    assert reordered.status_code == http.HTTPStatus.OK


def test_break_waits_for_every_result_of_the_preliminary_rounds() -> None:
    """A missing result could change who breaks."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        proposal = client.get("/api/v1/break-categories/1/break/proposal")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/preliminary-round-unfinished"
    assert proposal.status_code == http.HTTPStatus.CONFLICT
    assert proposal.json() == response.json()


def test_break_waits_for_an_earlier_break_that_it_cannot_share_teams_with() -> None:
    """Until the open break is made, nobody knows which ESL teams it takes."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, multiple_breaks="forbidden")
        proposal = client.get("/api/v1/break-categories/2/break/proposal")
        response = client.put(
            "/api/v1/break-categories/2/break",
            json={"team_ids": [5, 6, 7, 8], "ties": [[5, 6, 7, 8]]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/earlier-break-not-made"
    assert proposal.status_code == http.HTTPStatus.CONFLICT
    assert proposal.json() == response.json()


def test_break_needs_as_many_contenders_as_its_size() -> None:
    """The refusal says how many teams can break, so the size can be changed."""
    with http_client() as client:
        _add_teams(client, teams=3)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        proposal = client.get("/api/v1/break-categories/1/break/proposal")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3], "ties": [[1, 2, 3]]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/too-few-contenders"
    assert response.json()["contender_count"] == 3
    assert proposal.status_code == http.HTTPStatus.CONFLICT
    assert proposal.json() == response.json()


def test_category_that_does_not_exist_has_no_proposal() -> None:
    with http_client() as client:
        response = client.get("/api/v1/break-categories/1/break/proposal")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_break_says_when_a_corrected_result_has_changed_who_breaks() -> None:
    """The break is kept as it was made, for the director to make again."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={2: 80, 4: 75, 1: 70, 3: 65}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [2, 4, 1, 3], "ties": [[2, 4, 1, 3]]},
        )
        _save_result(client, points={4: 75, 1: 70, 3: 65, 2: 60}, revision=1)
        saved = client.get("/api/v1/break-categories/1/break").json()

    assert saved["team_ids"] == [2, 4, 1, 3]
    assert saved["follows_standings"] is False


def test_deleted_break_is_not_found() -> None:
    """A break that has not been made cannot be deleted."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        deleted = client.delete("/api/v1/break-categories/1/break")
        deleted_again = client.delete("/api/v1/break-categories/1/break")
        response = client.get("/api/v1/break-categories/1/break")

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert deleted_again.status_code == http.HTTPStatus.NOT_FOUND
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_break_cannot_change_once_its_first_round_is_drawn() -> None:
    """The teams are in debates, so the break can be neither remade nor deleted."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _draw_the_final(client)
        remade = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1], "ties": [[4, 3, 2, 1]]},
        )
        deleted = client.delete("/api/v1/break-categories/1/break")

    assert remade.status_code == http.HTTPStatus.CONFLICT
    assert deleted.status_code == http.HTTPStatus.CONFLICT
    assert remade.json()["type"] == "/problems/break-drawn"
    assert deleted.json()["type"] == "/problems/break-drawn"


def test_break_can_be_remade_once_the_draw_is_deleted() -> None:
    """A mistake that is found after the draw can still be put right."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        _draw_the_final(client)
        client.delete("/api/v1/rounds/1/draw")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1], "ties": [[4, 3, 2, 1]]},
        )

    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["team_ids"] == [4, 3, 2, 1]


def test_team_that_breaks_cannot_become_a_swing_team() -> None:
    """A swing team only makes up the numbers, so it cannot break."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]},
        )
        response = client.patch("/api/v1/teams/1", json={"kind": "swing"})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-in-break"


@pytest.mark.parametrize(
    "team_id",
    [
        pytest.param(1, id="breaks"),
        pytest.param(5, id="was in a tie for the last place"),
    ],
)
def test_team_that_a_break_names_cannot_be_deleted(team_id: int) -> None:
    """The break would no longer say how it was made."""
    with http_client() as client:
        _add_teams(client, teams=5)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4, 5]]},
        ).raise_for_status()
        refused = client.delete(f"/api/v1/teams/{team_id}")
        client.delete("/api/v1/break-categories/1/break").raise_for_status()
        deleted = client.delete(f"/api/v1/teams/{team_id}")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/team-in-break"
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
