import http
from collections.abc import Mapping
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_tournament(
    client: TestClient, *, teams: int, rooms: int, format_: str
) -> None:
    """Add a tournament whose teams have one speaker each, with the team's ID."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Open",
            "slug": "manchester",
            "regulations": {"format": format_},
        },
    ).raise_for_status()
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )
        client.post(
            "/api/v1/speakers",
            json={"name": "Alan Turing", "team_id": team_id, "institution_id": None},
        )
    for number in range(1, rooms + 1):
        client.post(
            "/api/v1/rooms",
            json={"name": f"Room {number}.204", "tournament_id": 1},
        )


def _draw_round(client: TestClient, *, swing_team_ids: Sequence[int]) -> None:
    """Draw round 1 with swing teams, who have the next IDs, standing by."""
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    for team_id in swing_team_ids:
        client.post(
            "/api/v1/teams",
            json={"name": f"Swing {team_id}", "tournament_id": 1, "kind": "swing"},
        )
    client.patch(
        "/api/v1/rounds/1/availability",
        json={
            "teams": [
                {"team_id": team_id, "is_available": False}
                for team_id in swing_team_ids
            ],
        },
    ).raise_for_status()
    client.post("/api/v1/rounds/1/draw").raise_for_status()


def _draw_two_debates(client: TestClient) -> None:
    """Draw a British Parliamentary round for teams 1 to 8, with swing team 9."""
    _add_tournament(client, teams=8, rooms=2, format_="british_parliamentary")
    _draw_round(client, swing_team_ids=[9])


def _get_teams(client: TestClient, debate_id: int) -> dict[str, int]:
    debate = client.get(f"/api/v1/debates/{debate_id}").json()
    return dict(debate["team_ids"])


def _edit(
    client: TestClient,
    team_ids: Mapping[int, Mapping[str, int]],
    *,
    revision: int = 0,
) -> httpx2.Response:
    """Ask for debates, by ID, to have these teams."""
    return client.patch(
        "/api/v1/rounds/1/draw/teams",
        json={
            "debates": [
                {"debate_id": debate_id, "revision": revision, "team_ids": teams}
                for debate_id, teams in team_ids.items()
            ],
        },
    )


def _save_result(client: TestClient) -> None:
    """Save a result for debate 1 that ranks the teams by their position."""
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    speeches = {
        position: [{"speaker_id": team_id, "points": points[position]}] * 2
        for position, team_id in _get_teams(client, 1).items()
    }
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def test_swing_team_takes_the_place_of_one_that_is_missing() -> None:
    """A new draw would then have the swing team too, and leave the other one out."""
    with http_client() as client:
        _draw_two_debates(client)
        drawn = _get_teams(client, 1)
        other = client.get("/api/v1/debates/2").json()
        response = _edit(client, {1: drawn | {"closing_government": 9}})
        teams = client.get("/api/v1/rounds/1/availability").json()["teams"]

    [edited] = [debate for debate in response.json() if debate["id"] == 1]
    assert response.status_code == http.HTTPStatus.OK
    assert edited["team_ids"] == drawn | {"closing_government": 9}
    assert edited["revision"] == 1
    assert other in response.json()
    assert [team["team_id"] for team in teams if not team["is_available"]] == [
        drawn["closing_government"],
    ]


def test_teams_swap_debates_at_the_same_time() -> None:
    """Neither can move first, because each needs the place that the other leaves."""
    with http_client() as client:
        _draw_two_debates(client)
        first = _get_teams(client, 1)
        second = _get_teams(client, 2)
        first_after = first | {"opening_government": second["closing_opposition"]}
        second_after = second | {"closing_opposition": first["opening_government"]}
        response = _edit(client, {1: first_after, 2: second_after})

    edited = {debate["id"]: debate["team_ids"] for debate in response.json()}
    assert edited == {1: first_after, 2: second_after}


def test_debate_with_a_result_can_have_its_positions_put_right() -> None:
    """Teams that debated in each other's positions keep the points that they got."""
    with http_client() as client:
        _draw_two_debates(client)
        _save_result(client)
        before = client.get("/api/v1/debates/1").json()
        drawn = before["team_ids"]
        debated = drawn | {
            "opening_government": drawn["opening_opposition"],
            "opening_opposition": drawn["opening_government"],
        }
        _edit(client, {1: debated}, revision=1).raise_for_status()
        after = client.get("/api/v1/debates/1").json()

    points_before = {team["team_id"]: team for team in before["team_results"]}
    points_after = {team["team_id"]: team for team in after["team_results"]}
    assert after["team_ids"] == debated
    assert points_after == points_before


def test_debate_with_a_result_keeps_its_teams() -> None:
    """The points are for the teams that debated."""
    with http_client() as client:
        _draw_two_debates(client)
        _save_result(client)
        teams = _get_teams(client, 1) | {"opening_government": 9}
        response = _edit(client, {1: teams}, revision=1)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-held"


def test_result_entered_meanwhile_does_not_stop_another_edit() -> None:
    """The request gives debate 1 as it was drawn, from before it had a result."""
    with http_client() as client:
        _draw_two_debates(client)
        first = _get_teams(client, 1)
        second = _get_teams(client, 2) | {"opening_government": 9}
        _save_result(client)
        response = _edit(client, {1: first, 2: second})

    edited = {debate["id"]: debate["team_ids"] for debate in response.json()}
    assert edited == {1: first, 2: second}


def test_debate_with_feedback_keeps_its_teams() -> None:
    """The feedback is from one of them, but their positions can be put right."""
    with http_client() as client:
        _draw_two_debates(client)
        client.post(
            "/api/v1/judges",
            json={
                "name": "Emmeline Pankhurst",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                    },
                ],
            },
        ).raise_for_status()
        drawn = _get_teams(client, 1)
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": drawn["opening_government"]},
                "judge_id": 1,
                "score": 5,
            },
        ).raise_for_status()
        refused = _edit(client, {1: drawn | {"opening_government": 9}})
        debated = drawn | {
            "opening_government": drawn["opening_opposition"],
            "opening_opposition": drawn["opening_government"],
        }
        allowed = _edit(client, {1: debated})

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/debate-has-feedback"
    assert allowed.status_code == http.HTTPStatus.OK


def test_conflict_that_an_edit_brings_has_not_been_accepted() -> None:
    """The judge was put on the debate before the swing team was."""
    with http_client() as client:
        _draw_two_debates(client)
        client.post("/api/v1/institutions", json={"name": "Zagreb", "tournament_id": 1})
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada Lovelace", "team_id": 9, "institution_id": 1},
        ).raise_for_status()
        client.post(
            "/api/v1/judges",
            json={
                "name": "Ivana Horvat",
                "tournament_id": 1,
                "institution_id": 1,
                "highest_role": "chair",
                "base_score": 8,
            },
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "chair",
                        },
                    },
                ],
            },
        ).raise_for_status()
        drawn = _get_teams(client, 1)
        _edit(client, {1: drawn | {"opening_government": 9}}).raise_for_status()
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert judge["accepted_conflicts"] == []
    assert len(judge["unaccepted_conflicts"]) == 1


def test_team_that_has_withdrawn_cannot_join_a_debate() -> None:
    """It would make the debate a forfeit."""
    with http_client() as client:
        _draw_two_debates(client)
        client.put("/api/v1/teams/9/withdrawal", json={"round_id": 1})
        teams = _get_teams(client, 1) | {"opening_government": 9}
        response = _edit(client, {1: teams})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-withdrew"


def test_team_cannot_be_in_two_debates() -> None:
    """The request has to say who takes the place that the team leaves."""
    with http_client() as client:
        _draw_two_debates(client)
        moving = _get_teams(client, 2)["opening_government"]
        teams = _get_teams(client, 1) | {"opening_government": moving}
        response = _edit(client, {1: teams})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-in-multiple-debates"
    assert response.json()["team_ids"] == [moving]


@pytest.mark.parametrize(
    ("edit", "problem"),
    [
        pytest.param(
            {"debate_id": 3},
            "/problems/debates-not-in-draw",
            id="another draw's debate",
        ),
        pytest.param(
            {"revision": 1},
            "/problems/debate-changed",
            id="another revision",
        ),
        pytest.param(
            {"team_ids": {"proposition": 1, "opposition": 2}},
            "/problems/positions-not-in-format",
            id="another format's positions",
        ),
        pytest.param(
            {
                "team_ids": {
                    "opening_government": 1,
                    "opening_opposition": 2,
                    "closing_government": 3,
                    "closing_opposition": 99,
                },
            },
            "/problems/teams-not-found",
            id="unknown team",
        ),
    ],
)
def test_edit_that_does_not_fit_the_draw_is_refused(
    edit: Mapping[str, object],
    problem: str,
) -> None:
    """Debate 1 is at revision 0, and the tournament has teams 1 to 9."""
    with http_client() as client:
        _draw_two_debates(client)
        teams = _get_teams(client, 1) | {"opening_government": 9}
        response = client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={
                "debates": [
                    {"debate_id": 1, "revision": 0, "team_ids": teams, **edit},
                ],
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


def test_team_in_two_debates_at_once_is_invalid() -> None:
    """The request contradicts itself, whatever the draw is."""
    with http_client() as client:
        response = _edit(
            client,
            {
                1: {"proposition": 1, "opposition": 2},
                2: {"proposition": 1, "opposition": 3},
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "debates"]


@pytest.mark.parametrize(
    ("team_ids", "wrong"),
    [
        pytest.param(
            {"proposition": 1, "opposition": 1},
            [[]],
            id="team on both sides",
        ),
        pytest.param(
            {"proposition": 1},
            [["wsdc", "opposition"]],
            id="side without a team",
        ),
        pytest.param(
            {"proposition": 1, "negative": 2},
            [["wsdc", "opposition"], ["wsdc", "negative"]],
            id="sides of two formats",
        ),
        pytest.param({"middle": 1}, [[]], id="side of no format"),
    ],
)
def test_teams_have_to_fill_the_positions_of_a_debate(
    team_ids: Mapping[str, int],
    wrong: list[list[str]],
) -> None:
    """The errors are about one kind of debate, not every one that this is not."""
    with http_client() as client:
        response = _edit(client, {1: team_ids})

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert [error["loc"] for error in response.json()["errors"]] == [
        ["body", "debates", 0, "team_ids", *path] for path in wrong
    ]


def test_debate_cannot_be_edited_twice_at_once() -> None:
    """A request that gives a debate two sets of teams is invalid."""
    with http_client() as client:
        response = client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "revision": 0,
                        "team_ids": {"proposition": 1, "opposition": 2},
                    },
                    {
                        "debate_id": 1,
                        "revision": 0,
                        "team_ids": {"proposition": 3, "opposition": 4},
                    },
                ],
            },
        )

    [error] = response.json()["errors"]
    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert error["loc"] == ["body", "debates"]


def test_round_without_a_draw_has_no_teams_to_edit() -> None:
    """The teams that are available can change instead."""
    with http_client() as client:
        _add_tournament(client, teams=4, rooms=1, format_="british_parliamentary")
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = _edit(client, {1: {"proposition": 1, "opposition": 2}})

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def _draw_final(client: TestClient, *, size: int) -> None:
    """Draw the final of an Open break that the best teams reach."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": size,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()
    eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()
    proposal = client.get(
        "/api/v1/break-categories/1/break/proposal",
        params={"order": [entry["standing"]["team_id"] for entry in eligible]},
    ).json()
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": proposal["team_ids"], "ties": proposal["ties"]},
    ).raise_for_status()
    final = client.post(
        "/api/v1/rounds",
        json={
            "name": "Final",
            "sequence": 1,
            "tournament_id": 1,
            "kind": "elimination",
        },
    ).json()
    client.patch("/api/v1/break-categories/1", json={"round_ids": [final["id"]]})
    client.post(f"/api/v1/rounds/{final['id']}/draw").raise_for_status()


def test_elimination_round_keeps_its_teams() -> None:
    """Its teams broke, so nobody else can take their places."""
    with http_client() as client:
        _add_tournament(client, teams=5, rooms=1, format_="british_parliamentary")
        _draw_final(client, size=4)
        response = _edit(client, {1: _get_teams(client, 1)})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/elimination-round"


def _draw_forfeits(client: TestClient, *, debates: int) -> None:
    """Draw a WSDC round, then have the opposition in every debate withdraw from it.

    There is a swing team for each debate, after the other teams.
    """
    teams = 2 * debates
    _add_tournament(client, teams=teams, rooms=debates, format_="wsdc")
    client.patch(
        "/api/v1/tournaments/1",
        json={"regulations": {"format": "wsdc", "draw_method": "round_by_round"}},
    ).raise_for_status()
    _draw_round(client, swing_team_ids=range(teams + 1, teams + debates + 1))
    for debate_id in range(1, debates + 1):
        client.put(
            f"/api/v1/teams/{_get_teams(client, debate_id)['opposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()


def test_swing_team_makes_a_forfeited_debate_go_ahead() -> None:
    """The swing team takes the place of the one that withdrew."""
    with http_client() as client:
        _draw_forfeits(client, debates=1)
        forfeited = client.get("/api/v1/debates/1").json()
        edited = forfeited["team_ids"] | {"opposition": 3}
        [debate] = _edit(client, {1: edited}, revision=1).json()

    assert forfeited["status"] == "forfeited"
    assert debate["status"] == "to_be_held"
    assert debate["team_ids"] == edited


def test_team_that_has_withdrawn_cannot_join_a_forfeited_debate() -> None:
    """The swing team withdrew as well, and the debate would still not go ahead."""
    with http_client() as client:
        _draw_forfeits(client, debates=1)
        client.put(
            "/api/v1/teams/3/withdrawal", json={"round_id": 1}
        ).raise_for_status()
        teams = _get_teams(client, 1) | {"opposition": 3}
        response = _edit(client, {1: teams}, revision=1)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-withdrew"


def test_opponents_of_two_teams_that_withdrew_can_meet() -> None:
    """The teams that withdrew are put together, in the one debate that is not held."""
    with http_client() as client:
        _draw_forfeits(client, debates=2)
        first = _get_teams(client, 1)
        second = _get_teams(client, 2)
        meeting = {
            "proposition": first["proposition"],
            "opposition": second["proposition"],
        }
        withdrawn = {
            "proposition": first["opposition"],
            "opposition": second["opposition"],
        }
        response = _edit(client, {1: meeting, 2: withdrawn}, revision=1)

    statuses = {debate["id"]: debate["status"] for debate in response.json()}
    assert statuses == {1: "to_be_held", 2: "forfeited"}


def test_team_that_came_back_is_not_replaced_by_an_old_request() -> None:
    """The swing team was to take its place while the debate was a forfeit."""
    with http_client() as client:
        _draw_forfeits(client, debates=1)
        drawn = _get_teams(client, 1)
        client.delete(
            f"/api/v1/teams/{drawn['opposition']}/withdrawal"
        ).raise_for_status()
        response = _edit(client, {1: drawn | {"opposition": 3}}, revision=1)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/debate-changed"


def test_debates_that_go_ahead_after_all_need_rooms() -> None:
    """They gave theirs up as forfeits, and nothing is saved if they get none back."""
    with http_client() as client:
        _draw_forfeits(client, debates=2)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={
                "rooms": [
                    {"room_id": 1, "is_available": False},
                    {"room_id": 2, "is_available": False},
                ],
            },
        ).raise_for_status()
        first = _get_teams(client, 1) | {"opposition": 5}
        second = _get_teams(client, 2) | {"opposition": 6}
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        availability = client.get("/api/v1/rounds/1/availability").json()
        response = _edit(client, {1: first, 2: second}, revision=1)
        debates_after = client.get(
            "/api/v1/debates", params={"tournament_id": 1}
        ).json()
        availability_after = client.get("/api/v1/rounds/1/availability").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/room-shortage"
    assert response.json()["missing_rooms"] == 2
    assert debates_after == debates
    assert availability_after == availability


def test_teams_cannot_change_once_an_elimination_round_is_drawn() -> None:
    """They broke on who won by a forfeit, but positions can still be put right."""
    with http_client() as client:
        _draw_forfeits(client, debates=2)
        _draw_final(client, size=2)
        drawn = _get_teams(client, 1)
        refused = _edit(client, {1: drawn | {"opposition": 5}}, revision=1)
        other_sides = {
            "proposition": drawn["opposition"],
            "opposition": drawn["proposition"],
        }
        allowed = _edit(client, {1: other_sides}, revision=1)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert refused.json()["type"] == "/problems/later-round-drawn"
    assert allowed.status_code == http.HTTPStatus.OK
