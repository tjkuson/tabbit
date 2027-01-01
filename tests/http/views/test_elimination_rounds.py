import http
import json

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _make_open_break(client: TestClient, *teams: str) -> None:
    """Add a tournament with two rooms where these teams, all level, break in order."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    client.post("/tournaments/iv/rounds/1/delete")
    for team in teams:
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none", "none"],
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": "Room 3.204\nRoom 4.209"})
    client.post(
        "/tournaments/iv/breaks",
        data={
            "name": "Open",
            "sequence": 1,
            "size": len(teams),
            "multiple_breaks": "allowed",
            "eligible_teams": "every_team",
        },
    )
    team_ids = [*range(1, len(teams) + 1)]
    client.post(
        "/tournaments/iv/breaks/1/break",
        data={"choice": json.dumps({"team_ids": team_ids, "ties": [team_ids]})},
    )


def _draw_final(client: TestClient) -> None:
    """Draw the final of an Open break of four teams, as debate 1 in round 2."""
    _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
    client.post(
        "/tournaments/iv/rounds/elimination",
        data={"sequence": 1, "name": "Final"},
    )
    client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
    client.post("/tournaments/iv/rounds/2/draw")


def _choose_semi_finals(client: TestClient) -> None:
    """Give an Open break of eight teams rounds 2 and 3, its semi-finals and final."""
    _make_open_break(
        client,
        "Manchester A",
        "Imperial A",
        "Oxford A",
        "Zagreb A",
        "Manchester B",
        "Imperial B",
        "Oxford B",
        "Zagreb B",
    )
    client.post(
        "/tournaments/iv/rounds/elimination",
        data={"sequence": 1, "name": "Semi-finals"},
    )
    client.post(
        "/tournaments/iv/rounds/elimination",
        data={"sequence": 2, "name": "Final"},
    )
    client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2, 3]})


def _draw_semi_finals(client: TestClient) -> None:
    """Draw the semi-finals of an Open break of eight teams, as debates 1 and 2."""
    _choose_semi_finals(client)
    client.post("/tournaments/iv/rounds/2/draw")


def test_elimination_round_says_what_it_waits_for() -> None:
    """A round that cannot be drawn says which category is not ready, and why."""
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
            "/tournaments/iv/breaks",
            data={
                "name": "Open",
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "every_team",
            },
        )
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        without_category = client.get("/tournaments/iv/rounds/2")
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        with_category = client.get("/tournaments/iv/rounds/2")
        refused = client.post("/tournaments/iv/rounds/2/draw")

    assert "No break category has this round." in without_category.text
    assert "cannot be drawn, because its break has not been made." in with_category.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_elimination_round_waits_for_a_preliminary_round_added_since_the_break() -> (
    None
):
    """The page names the round to finish in place of offering the draw."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/rounds", data={"sequence": 1})
        page = client.get("/tournaments/iv/rounds/2")
        refused = client.post("/tournaments/iv/rounds/2/draw")

    assert "Round 1</a> has to be finished first." in page.text
    assert "Draw Final" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_elimination_round_is_drawn_from_the_break() -> None:
    """Drawing a break's first round shows its debates and a link to each result."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        before = client.get("/tournaments/iv/rounds/2")
        drawn = client.post("/tournaments/iv/rounds/2/draw")

    assert "Open</a>: 1 debate." in before.text
    assert "Open 1" in drawn.text
    assert "Manchester A" in drawn.text
    assert (
        "/tournaments/iv/debates/1/british-parliamentary-elimination-result"
        in drawn.text
    )


def test_elimination_round_needs_a_room_for_each_debate() -> None:
    """A round with fewer rooms than debates says so, and is not drawn."""
    with http_client() as client:
        _choose_semi_finals(client)
        client.post("/tournaments/iv/rooms/2/delete")
        page = client.get("/tournaments/iv/rounds/2")
        refused = client.post("/tournaments/iv/rounds/2/draw")

    assert "2 debates to draw, but 1 room available." in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_undrawn_elimination_round_shows_what_it_is_short_of() -> None:
    """Its debates are counted from the size of each break, before any is made."""
    with http_client() as client:
        _choose_semi_finals(client)
        client.post("/tournaments/iv/breaks/1/break/delete")
        client.post("/tournaments/iv/rooms/2/delete")
        totals = client.get("/tournaments/iv/availability/rooms")

    assert "0 (2 chairs short)" in totals.text
    assert "0 (1 chair short)" in totals.text
    assert "1 (1 short)" in totals.text
    assert totals.text.count("short)") == 3


def test_category_with_the_wrong_number_of_rounds_has_no_debates_to_count() -> None:
    """A category's debates are not counted until it has every round of its break."""
    with http_client() as client:
        _choose_semi_finals(client)
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [3]})
        totals = client.get("/tournaments/iv/availability/rooms")

    assert "short)" not in totals.text


def test_team_in_two_categories_stops_the_round_that_they_share() -> None:
    """A team that breaks twice cannot debate for both categories at once."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Plate",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "every_team",
            },
        )
        client.post(
            "/tournaments/iv/breaks/2/break",
            data={"choice": '{"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4]]}'},
        )
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Finals"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/breaks/2/rounds", data={"round_ids": [2]})
        page = client.get("/tournaments/iv/rounds/2")

    assert "Imperial A, Manchester A, Oxford A, Zagreb A would be in more" in page.text
    assert "Draw Finals" not in page.text


def test_debate_is_named_after_its_category_wherever_it_is_listed() -> None:
    """The draw to project and the page for judges say which break a debate is in."""
    with http_client() as client:
        _draw_final(client)
        draw = client.get("/tournaments/iv/rounds/2/draw")
        panels = client.get("/tournaments/iv/rounds/2/draw/judges")

    assert "<td>Open 1</td>" in draw.text
    assert "Room 3.204: Open 1" in panels.text


def test_judge_outside_the_judge_break_has_no_box_to_tick() -> None:
    """The grid, and the page of a debate that they are on, both say why."""
    with http_client() as client:
        _draw_final(client)
        for judge in ("Mary Somerville", "Ivana Horvat"):
            client.post(
                "/tournaments/iv/judges",
                data={
                    "name": judge,
                    "institution_id": "none",
                    "highest_role": "chair",
                    "base_score": 8,
                },
            )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 1, "role": "chair"},
        )
        client.post("/tournaments/iv/judge-break", data={"judge_ids": [2]})
        grid = client.get("/tournaments/iv/availability/judges")
        panels = client.get("/tournaments/iv/rounds/2/draw/judges")

    assert grid.text.count("Not in the judge break") == 1
    assert grid.text.count('type="checkbox"') == 1
    assert "chair in Room 3.204 (not in the" in panels.text


def test_final_has_one_winner() -> None:
    """A final's result names one team, and a result that names two is refused."""
    with http_client() as client:
        _draw_final(client)
        page = client.get(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result"
        )
        refused = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        saved = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={"revision": 0, "advancing": ["opening_government"]},
        )

    assert "The team that won" in page.text
    assert refused.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "The number of teams ticked has to be 1." in refused.text
    assert "Every result has been entered." in saved.text
    assert saved.text.count("(won)") == 1


def test_saved_result_opens_for_correction() -> None:
    """A debate's result page ticks the teams that were saved as advancing."""
    with http_client() as client:
        _draw_semi_finals(client)
        saved = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={
                "revision": 0,
                "advancing": ["opening_government", "closing_opposition"],
            },
        )
        page = client.get(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result"
        )

    assert saved.text.count("(advanced)") == 2
    assert "The 2 teams that advance" in page.text
    assert page.text.count("checked") == 2


def test_result_saved_elsewhere_is_not_replaced() -> None:
    """A result from a page that was opened before another was saved is refused."""
    with http_client() as client:
        _draw_final(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={"revision": 0, "advancing": ["opening_government"]},
        )
        refused = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={"revision": 0, "advancing": ["closing_opposition"]},
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "its saved result is not the same as yours" in refused.text
    assert refused.text.count("<strong>Different</strong>") == 2
    assert "Replace the saved result</button>" in refused.text


def test_result_is_fixed_once_the_next_round_is_drawn() -> None:
    """A semi-final cannot be corrected after the final is drawn from it."""
    with http_client() as client:
        _draw_semi_finals(client)
        for debate_id in (1, 2):
            client.post(
                f"/tournaments/iv/debates/{debate_id}/british-parliamentary-elimination-result",
                data={
                    "revision": 0,
                    "advancing": ["opening_government", "opening_opposition"],
                },
            )
        client.post("/tournaments/iv/rounds/3/draw")
        refused = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={
                "revision": 1,
                "advancing": ["closing_government", "closing_opposition"],
            },
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert '/rounds/3" target="_blank">Delete the draw for Final</a>' in refused.text


def test_drawn_break_is_not_pointed_out_before_its_later_rounds() -> None:
    """A break that can no longer be made again is not worth a warning at the draw."""
    with http_client() as client:
        _draw_semi_finals(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={
                "revision": 0,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )
        client.post(
            "/tournaments/iv/debates/2/british-parliamentary-elimination-result",
            data={
                "revision": 0,
                "advancing": ["opening_government", "opening_opposition"],
            },
        )
        client.post("/tournaments/iv/breaks/1/excluded-teams", data={"team_id": 1})
        category = client.get("/tournaments/iv/breaks/1")
        final = client.get("/tournaments/iv/rounds/3")

    assert (
        "This break no longer follows the standings and the tournament's rules."
        in category.text
    )
    assert "Draw Final" in final.text
    assert (
        "no longer follows the standings and the tournament's rules." not in final.text
    )


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(
            "british-parliamentary-preliminary-result",
            id="british parliamentary",
        ),
        pytest.param("wsdc-result", id="wsdc"),
    ],
)
def test_elimination_debate_has_no_result_for_speaker_points(result: str) -> None:
    """The pages for results with points are not found for an elimination debate."""
    with http_client() as client:
        _draw_final(client)
        response = client.get(f"/tournaments/iv/debates/1/{result}")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_preliminary_debate_has_no_elimination_result() -> None:
    """The page for an elimination result is not found for a preliminary debate."""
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
        for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
            client.post(
                "/tournaments/iv/teams",
                data={
                    "name": team,
                    "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                    "institution_ids": ["none", "none"],
                },
            )
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        client.post("/tournaments/iv/rounds/1/draw")
        response = client.get(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result"
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_team_page_shows_who_won_an_elimination_debate() -> None:
    """A team's page says whether it won or lost each elimination debate."""
    with http_client() as client:
        _draw_final(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-elimination-result",
            data={"revision": 0, "advancing": ["opening_government"]},
        )
        team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
        winner = client.get(f"/tournaments/iv/teams/{team_ids['opening_government']}")
        loser = client.get(f"/tournaments/iv/teams/{team_ids['closing_opposition']}")

    assert "Won" in winner.text
    assert "Lost" in loser.text


def test_team_in_a_break_is_kept() -> None:
    """A team that breaks cannot be deleted, and its page names the break."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        page = client.get("/tournaments/iv/teams/1")
        refused = client.post("/tournaments/iv/teams/1/delete")

    assert "Breaks in <a" in page.text
    assert "Delete Manchester A" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_teams_are_not_ticked_for_elimination_rounds() -> None:
    """The grid for teams leaves out elimination rounds. The one for judges has them."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        teams = client.get("/tournaments/iv/availability/teams")
        judges = client.get("/tournaments/iv/availability/judges")

    assert "Final" not in teams.text
    assert "Final" in judges.text


def test_preliminary_round_can_be_added_after_an_elimination_round() -> None:
    """Each kind of round has its own numbers, and the final stays last."""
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
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        offered = client.get("/tournaments/iv")
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        added = client.get("/tournaments/iv")

    assert "Add Round 2" in offered.text
    assert added.text.index(">Round 2</a>") < added.text.index(">Final</a>")


def test_preliminary_round_is_not_offered_once_an_elimination_round_is_drawn() -> None:
    """The break was made from the standings of the preliminary rounds there were."""
    with http_client() as client:
        _draw_final(client)
        page = client.get("/tournaments/iv")
        refused = client.post("/tournaments/iv/rounds", data={"sequence": 1})

    assert "Add Round" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_later_round_of_a_drawn_break_can_still_be_chosen() -> None:
    """The form keeps the round that is drawn and offers the rounds after it."""
    with http_client() as client:
        _draw_semi_finals(client)
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 3, "name": "Grand final"},
        )
        page = client.get("/tournaments/iv/breaks/1")
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2, 4]})
        category = client.get("/api/v1/break-categories/1").json()

    assert '<input type="hidden" name="round_ids" value="2">' in page.text
    assert '<label for="round-4">Grand final</label>' in page.text
    assert category["round_ids"] == [2, 4]


def test_drawn_round_stays_before_the_other_rounds_of_its_break() -> None:
    """A round held before the drawn one is not offered, and is refused if sent."""
    with http_client() as client:
        _make_open_break(
            client,
            "Manchester A",
            "Imperial A",
            "Oxford A",
            "Zagreb A",
            "Manchester B",
            "Imperial B",
            "Oxford B",
            "Zagreb B",
        )
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Novice final"},
        )
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 2, "name": "Semi-finals"},
        )
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 3, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [3, 4]})
        client.post("/tournaments/iv/rounds/3/draw")
        page = client.get("/tournaments/iv/breaks/1")
        refused = client.post(
            "/tournaments/iv/breaks/1/rounds",
            data={"round_ids": [2, 3]},
        )

    assert '<label for="round-4">Final</label>' in page.text
    assert '<label for="round-2">Novice final</label>' not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_round_waits_while_a_team_of_its_break_cannot_break() -> None:
    """The page offers no draw of a break that has to be made again first."""
    with http_client() as client:
        _make_open_break(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/breaks/1/excluded-teams", data={"team_id": 4})
        page = client.get("/tournaments/iv/rounds/2")

    assert "a team of its break can no longer break in it." in page.text
    assert "Draw Final" not in page.text
    assert (
        "no longer follows the standings and the tournament's rules." not in page.text
    )


def test_elimination_round_with_another_name_does_not_take_the_same_place() -> None:
    """Only the same form sent twice is taken for a repeat."""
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
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Open final"},
        )
        repeated = client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Open final"},
            follow_redirects=False,
        )
        refused = client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Novice final"},
        )
        page = client.get("/tournaments/iv")

    assert repeated.status_code == http.HTTPStatus.SEE_OTHER
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert page.text.count(">Open final</a>") == 1


def test_later_round_of_a_drawn_break_cannot_be_deleted() -> None:
    """The final's page stops offering to delete it once the semi-finals are drawn."""
    with http_client() as client:
        _draw_semi_finals(client)
        final = client.get("/tournaments/iv/rounds/3")
        refused = client.post("/tournaments/iv/rounds/3/delete")

    assert "Delete Final" not in final.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_standings_do_not_wait_for_the_results_of_an_elimination_round() -> None:
    """Only the result of a preliminary round can change the standings."""
    with http_client() as client:
        _draw_final(client)
        standings = client.get("/tournaments/iv/team-standings")

    assert "Manchester A" in standings.text
    assert "is missing" not in standings.text
