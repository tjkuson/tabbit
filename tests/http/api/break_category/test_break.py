import http

from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, teams: int) -> None:
    """Add a tournament with teams of one speaker, whose ID is the team's."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "format": "british_parliamentary",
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
    """Give both speeches of each team in debate 1 these points."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    speeches = {
        position: [{"speaker_id": team_id, "points": points[team_id]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": revision,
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
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={1: 70, 2: 80, 3: 65, 4: 75}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        made = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [2, 4, 1, 3]},
        )
        made_again = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [2, 4, 1, 3]},
        )
        saved = client.get("/api/v1/break-categories/1/break").json()

    assert made.status_code == http.HTTPStatus.CREATED
    assert made_again.status_code == http.HTTPStatus.OK
    assert made.json() == {"team_ids": [2, 4, 1, 3], "follows_standings": True}
    assert saved == made.json()


def test_break_cannot_put_a_worse_team_first() -> None:
    """The seeds are the order of the standings, which decides who meets whom."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={1: 70, 2: 80, 3: 65, 4: 75}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 2, 1, 3]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/break-not-from-standings"


def test_team_cannot_break_twice() -> None:
    """Naming a team twice is a mistake in the request, whatever the standings are."""
    with http_client() as client:
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 1, 2, 3]},
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "team_ids"]


def test_break_cannot_take_a_team_from_a_later_break_that_is_drawn() -> None:
    """The later break forbids multiple breaks, and its draw cannot drop the team."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, multiple_breaks="forbidden")
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
        client.put("/api/v1/break-categories/2/break", json={"team_ids": [5, 6, 7, 8]})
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
            json={"team_ids": [1, 2, 3, 5]},
        )
        reordered = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1]},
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
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/preliminary-round-unfinished"


def test_break_waits_for_an_earlier_break_that_it_cannot_share_teams_with() -> None:
    """Until the open break is made, nobody knows which ESL teams it takes."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        _add_category(client, "ESL", sequence=2, multiple_breaks="forbidden")
        response = client.put(
            "/api/v1/break-categories/2/break",
            json={"team_ids": [5, 6, 7, 8]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/earlier-break-not-made"


def test_break_needs_as_many_contenders_as_its_size() -> None:
    """The refusal says how many teams can break, so the size can be changed."""
    with http_client() as client:
        _add_teams(client, teams=3)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/too-few-contenders"
    assert response.json()["contender_count"] == 3


def test_break_says_when_a_corrected_result_has_changed_who_breaks() -> None:
    """The break is kept as it was made, for the director to make again."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _draw_a_round(client)
        _save_result(client, points={1: 70, 2: 80, 3: 65, 4: 75}, revision=0)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [2, 4, 1, 3]})
        _save_result(client, points={1: 70, 2: 60, 3: 65, 4: 75}, revision=1)
        saved = client.get("/api/v1/break-categories/1/break").json()

    assert saved == {"team_ids": [2, 4, 1, 3], "follows_standings": False}


def test_deleted_break_is_not_found() -> None:
    """A break that has not been made cannot be deleted."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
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
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
        _draw_the_final(client)
        remade = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1]},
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
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
        _draw_the_final(client)
        client.delete("/api/v1/rounds/1/draw")
        response = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [4, 3, 2, 1]},
        )

    assert response.status_code == http.HTTPStatus.OK
    assert response.json()["team_ids"] == [4, 3, 2, 1]


def test_team_that_breaks_cannot_become_a_swing_team() -> None:
    """A swing team only makes up the numbers, so it cannot break."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
        response = client.patch("/api/v1/teams/1", json={"kind": "swing"})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-breaks"


def test_team_that_breaks_cannot_be_deleted() -> None:
    """Its seed would be left empty."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1, multiple_breaks="allowed")
        client.put("/api/v1/break-categories/1/break", json={"team_ids": [1, 2, 3, 4]})
        response = client.delete("/api/v1/teams/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-breaks"
