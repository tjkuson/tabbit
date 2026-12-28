import http
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *names: str, rounds: int) -> None:
    """Add teams to a tournament with one room, with speakers 1 to 3 on team 1."""
    client.post(
        "/",
        data={
            "name": "Manchester Schools",
            "slug": "schools",
            "format": "wsdc",
            "rounds": rounds,
        },
    )
    for name in names:
        client.post(
            "/tournaments/schools/teams",
            data={
                "name": name,
                "speaker_names": ["Alan Turing", "Ada Lovelace", "Mary Somerville"],
                "institution_ids": ["none", "none", "none"],
            },
        )
    client.post("/tournaments/schools/rooms", data={"names": "Room 3.204"})


def _choose_round_by_round_draws(client: TestClient) -> None:
    """The rules would have every round drawn at once, as there are few teams."""
    client.post(
        "/tournaments/schools/regulations",
        data={"draw_method": "round_by_round", "ballot_count": "every_ballot"},
    ).raise_for_status()


def _add_chair(client: TestClient) -> None:
    """Put judge 1, Dorothy Hodgkin, on debate 1."""
    client.post(
        "/tournaments/schools/judges",
        data={
            "name": "Dorothy Hodgkin",
            "institution_id": "none",
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/tournaments/schools/debates/1/judges",
        data={"judge_id": 1, "role": "chair"},
    ).raise_for_status()


def _add_open_break(client: TestClient, *, size: int) -> httpx2.Response:
    return client.post(
        "/tournaments/schools/breaks",
        data={
            "name": "Open",
            "sequence": 1,
            "size": size,
            "multiple_breaks": "forbidden",
            "eligible_teams": "every_team",
        },
    )


def _make_open_break(client: TestClient, team_ids: Sequence[int]) -> None:
    """Have these teams break, in order of seed."""
    _add_open_break(client, size=len(team_ids))
    client.post(
        "/tournaments/schools/breaks/1/break",
        data={"team_ids": team_ids},
    ).raise_for_status()


def _draw_open_final(client: TestClient) -> None:
    """Draw the final of an Open break of two teams, as round 2."""
    client.post(
        "/tournaments/schools/rounds/elimination",
        data={"sequence": 1, "name": "Final"},
    )
    client.post("/tournaments/schools/breaks/1/rounds", data={"round_ids": 2})
    client.post("/tournaments/schools/rounds/2/draw").raise_for_status()


def _draw_only_a_final(client: TestClient) -> None:
    """Draw a final between teams 1 and 2, Manchester and Zagreb, as debate 1."""
    _add_teams(client, "Manchester", "Zagreb", rounds=1)
    client.post("/tournaments/schools/rounds/1/delete")
    _make_open_break(client, [1, 2])
    _draw_open_final(client)


def _fill_in_ballot(client: TestClient) -> dict[str, object]:
    """Fill in the page for debate 1, with a ballot for Manchester from judge 1."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    return {
        "revision": 0,
        "sides.proposition": team_ids["proposition"],
        "sides.opposition": team_ids["opposition"],
        "speakers.1.gave.first": 1,
        "speakers.1.gave.second": 2,
        "speakers.1.gave.third": 3,
        "speakers.1.gave.reply": 1,
        "speakers.2.gave.first": 4,
        "speakers.2.gave.second": 5,
        "speakers.2.gave.third": 6,
        "speakers.2.gave.reply": 4,
        "ballots.1.marks.1.first.style": 30,
        "ballots.1.marks.1.first.content": 28,
        "ballots.1.marks.1.first.strategy": 14,
        "ballots.1.marks.1.second.style": 30,
        "ballots.1.marks.1.second.content": 28,
        "ballots.1.marks.1.second.strategy": 14,
        "ballots.1.marks.1.third.style": 30,
        "ballots.1.marks.1.third.content": 28,
        "ballots.1.marks.1.third.strategy": 14,
        "ballots.1.marks.1.reply.style": 15,
        "ballots.1.marks.1.reply.content": 14,
        "ballots.1.marks.1.reply.strategy": 7,
        "ballots.1.marks.2.first.style": 28,
        "ballots.1.marks.2.first.content": 28,
        "ballots.1.marks.2.first.strategy": 14,
        "ballots.1.marks.2.second.style": 28,
        "ballots.1.marks.2.second.content": 28,
        "ballots.1.marks.2.second.strategy": 14,
        "ballots.1.marks.2.third.style": 28,
        "ballots.1.marks.2.third.content": 28,
        "ballots.1.marks.2.third.strategy": 14,
        "ballots.1.marks.2.reply.style": 14,
        "ballots.1.marks.2.reply.content": 14,
        "ballots.1.marks.2.reply.strategy": 7,
    }


def test_toss_gives_the_finalists_their_sides() -> None:
    """The draw only has their places, and the toss can still be corrected."""
    toss = "/tournaments/schools/debates/1/toss"
    with http_client() as client:
        _draw_only_a_final(client)
        drawn = client.get("/tournaments/schools/rounds/2")
        tossed = client.post(toss, data={"first_team_id": 2, "revision": 0})
        toss_page = client.get(toss)
        corrected = client.post(toss, data={"first_team_id": 1, "revision": 1})

    assert "Higher place: Manchester" in drawn.text
    assert "Enter toss</a>" in drawn.text
    assert "Proposition: Zagreb" in tossed.text
    assert "Enter result</a>" in tossed.text
    assert 'value="2" checked' in toss_page.text
    assert "Proposition: Manchester" in corrected.text


def test_finalists_do_not_have_to_be_told_the_sides_that_they_tossed_for() -> None:
    """The draw was announced with their places in the bracket."""
    with http_client() as client:
        _draw_only_a_final(client)
        client.put(
            "/api/v1/rounds/2/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": {"higher_place": 1, "lower_place": 2},
                        "judges": [],
                    },
                ],
            },
        ).raise_for_status()
        tossed = client.post(
            "/tournaments/schools/debates/1/toss",
            data={"first_team_id": 2, "revision": 0},
        )

    assert "It has not been announced" not in tossed.text
    assert "Changes to announce" not in tossed.text


def test_old_page_cannot_change_a_toss_that_was_entered_since() -> None:
    """The page shows the toss that the debate has now."""
    toss = "/tournaments/schools/debates/1/toss"
    with http_client() as client:
        _draw_only_a_final(client)
        client.post(toss, data={"first_team_id": 2, "revision": 0})
        refused = client.post(toss, data={"first_team_id": 1, "revision": 0})

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "and has this toss now" in refused.text
    assert 'name="revision" value="1"' in refused.text
    assert 'value="2" checked' in refused.text


def test_old_toss_page_says_that_a_walkover_has_no_toss() -> None:
    """The debate was saved as a walkover while the page was open."""
    with http_client() as client:
        _draw_only_a_final(client)
        client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        ).raise_for_status()
        refused = client.post(
            "/tournaments/schools/debates/1/toss",
            data={"first_team_id": 1, "revision": 0},
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "and has no toss" in refused.text


def test_ballots_of_a_final_wait_for_the_toss() -> None:
    """Its result page only offers a walkover until then."""
    result = "/tournaments/schools/debates/1/wsdc-result"
    with http_client() as client:
        _draw_only_a_final(client)
        page = client.get(result)
        refused = client.post(result, data={"revision": 0})

    assert "Enter the toss</a>" in page.text
    assert "Save result" not in page.text
    assert "Save walkover" in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_teams_keep_their_marks_if_the_toss_is_corrected_meanwhile() -> None:
    """The page was opened when Manchester proposed, and is saved after Zagreb does."""
    toss = "/tournaments/schools/debates/1/toss"
    result = "/tournaments/schools/debates/1/wsdc-result"
    with http_client() as client:
        _draw_only_a_final(client)
        _add_chair(client)
        client.post(toss, data={"first_team_id": 1, "revision": 0})
        form = _fill_in_ballot(client) | {"revision": 1}
        client.post(toss, data={"first_team_id": 2, "revision": 1})
        response = client.post(result, data=form)

    _, zagreb, manchester, _ = response.text.split("<caption>")
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Its teams or their positions were changed." in response.text
    assert 'value="30"' not in zagreb
    assert 'value="30"' in manchester


@pytest.mark.parametrize(
    ("page", "form"),
    [
        pytest.param("toss", {"first_team_id": 3, "revision": 0}, id="toss"),
        pytest.param(
            "wsdc-result/walkover",
            {"revision": 0, "absent": 3},
            id="walkover",
        ),
    ],
)
def test_team_from_another_debate_is_refused(page: str, form: dict[str, int]) -> None:
    """There is no team 3 in the final."""
    with http_client() as client:
        _draw_only_a_final(client)
        response = client.post(f"/tournaments/schools/debates/1/{page}", data=form)

    assert response.status_code == http.HTTPStatus.CONFLICT


def test_preliminary_debate_has_no_toss() -> None:
    """The draw gives its teams their sides."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        response = client.get("/tournaments/schools/debates/1/toss")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_final_cannot_be_a_walkover_for_nobody() -> None:
    """The page has one choice of absent team, and a request with both is refused."""
    with http_client() as client:
        _draw_only_a_final(client)
        page = client.get("/tournaments/schools/debates/1/wsdc-result")
        response = client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": [1, 2]},
        )

    assert page.text.count('type="radio"') == 2
    assert response.status_code == http.HTTPStatus.CONFLICT


def test_result_is_fixed_once_the_next_round_is_drawn() -> None:
    """Three teams break, so the semi-final decides who meets the first seed."""
    result = "/tournaments/schools/debates/1/wsdc-result"
    walkover = "/tournaments/schools/debates/1/wsdc-result/walkover"
    deletion = "/tournaments/schools/debates/1/result/delete"
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Zagreb", rounds=1)
        client.post("/tournaments/schools/rounds/1/delete")
        _make_open_break(client, [3, 1, 2])
        client.post(
            "/tournaments/schools/rounds/elimination",
            data={"sequence": 1, "name": "Semi-final"},
        )
        client.post(
            "/tournaments/schools/rounds/elimination",
            data={"sequence": 2, "name": "Final"},
        )
        client.post("/tournaments/schools/breaks/1/rounds", data={"round_ids": [2, 3]})
        client.post("/tournaments/schools/rounds/2/draw")
        _add_chair(client)
        client.post(
            "/tournaments/schools/debates/1/toss",
            data={"first_team_id": 1, "revision": 0},
        )
        old_page = _fill_in_ballot(client) | {"revision": 1}
        client.post(walkover, data={"revision": 1, "absent": 1}).raise_for_status()
        client.post("/tournaments/schools/rounds/3/draw").raise_for_status()
        absent = client.post(walkover, data={"revision": 2, "absent": 2})
        judged = client.post(result, data=old_page)
        deletion_page = client.get(deletion)
        deleted = client.post(deletion, data={"revision": 2})

    assert absent.status_code == http.HTTPStatus.CONFLICT
    assert "The next round has been drawn" in absent.text
    assert judged.status_code == http.HTTPStatus.CONFLICT
    assert "The next round has been drawn" in judged.text
    assert '/rounds/3" target="_blank">Delete the draw for Final</a>' in judged.text
    assert "Replace the saved result" not in judged.text
    assert "Delete result</button>" not in deletion_page.text
    assert deleted.status_code == http.HTTPStatus.CONFLICT


def test_ballots_are_counted_the_same_way_once_a_final_is_drawn() -> None:
    """Other teams might have been in it if they were counted another way."""
    with http_client() as client:
        _draw_only_a_final(client)
        response = client.post(
            "/tournaments/schools/regulations",
            data={"draw_method": "by_team_count", "ballot_count": "out_of_three"},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "ranked by how ballots are counted now" in response.text


def test_regulations_can_be_changed() -> None:
    """The page shows what was chosen."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        page = client.post(
            "/tournaments/schools/regulations",
            data={"draw_method": "in_advance", "ballot_count": "out_of_three"},
        )

    assert '<option value="in_advance" selected>' in page.text
    assert '<option value="out_of_three" selected>' in page.text


def test_every_preliminary_round_is_drawn_and_deleted_at_once() -> None:
    """Three teams meet each other in three rounds of one debate."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Zagreb", rounds=3)
        drawn = client.post(page)
        deleted = client.post(
            f"{page}/delete",
            data={
                "debates": [
                    '{"debate_id": 1, "revision": 0}',
                    '{"debate_id": 2, "revision": 0}',
                    '{"debate_id": 3, "revision": 0}',
                ],
            },
        )

    assert drawn.text.count(": drawn") == 3
    assert "Delete this draw</button>" in drawn.text
    assert deleted.text.count(": not drawn") == 3
    assert "Draw every preliminary round</button>" in deleted.text


def test_page_says_that_the_draw_to_delete_was_announced() -> None:
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        before = client.post(page)
        debate = client.get("/api/v1/debates/1").json()
        client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": debate["team_ids"],
                        "judges": [],
                    },
                ],
            },
        ).raise_for_status()
        after = client.get(page)

    assert "People have been told about this draw." not in before.text
    assert "People have been told about this draw." in after.text


def test_drawing_every_preliminary_round_twice_keeps_the_first_draw() -> None:
    """Somebody else may have pressed the button already."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post(page).raise_for_status()
        first = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        client.post(page).raise_for_status()
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert debates == first


def test_old_page_cannot_change_a_newer_preliminary_draw() -> None:
    """The page showed the draw that was deleted since."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post(page)
        client.post(
            f"{page}/delete", data={"debates": '{"debate_id": 1, "revision": 0}'}
        )
        client.post(page).raise_for_status()
        deleted = client.post(
            f"{page}/delete", data={"debates": '{"debate_id": 1, "revision": 0}'}
        )

    assert deleted.status_code == http.HTTPStatus.CONFLICT


def test_preliminary_draw_with_a_result_is_kept() -> None:
    """The page does not offer to delete it, and an older page cannot."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post(page)
        client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        ).raise_for_status()
        response = client.get(page)
        refused = client.post(
            f"{page}/delete", data={"debates": '{"debate_id": 1, "revision": 0}'}
        )

    assert "cannot be deleted while it has results" in response.text
    assert "Delete this draw</button>" not in response.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_preliminary_draw_with_judges_is_kept_until_they_are_off() -> None:
    """The round that they are in can take them all off at once."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post(page)
        _add_chair(client)
        with_judge = client.get(page)
        round_page = client.get("/tournaments/schools/rounds/1")

    assert "cannot be deleted while it has judges in Round 1." in with_judge.text
    assert "Delete this draw</button>" not in with_judge.text
    assert "Take every judge off</button>" in round_page.text


@pytest.mark.parametrize(
    ("teams", "rounds", "reason"),
    [
        pytest.param([], 1, "There are not enough teams.", id="no teams"),
        pytest.param(
            ["Manchester", "Imperial", "Zagreb"],
            2,
            "there have to be as many rounds as teams",
            id="odd number of teams",
        ),
        pytest.param(
            ["Manchester", "Zagreb"],
            2,
            "The most rounds that keep teams from meeting twice: 1.",
            id="too many rounds",
        ),
        pytest.param(
            ["Manchester", "Imperial", "Oxford", "Zagreb"],
            1,
            "Rooms still needed in one of the rounds: 1.",
            id="too few rooms",
        ),
    ],
)
def test_page_says_why_every_round_cannot_be_drawn_at_once(
    teams: list[str],
    rounds: int,
    reason: str,
) -> None:
    """There is one room."""
    page = "/tournaments/schools/preliminary-draw"
    with http_client() as client:
        _add_teams(client, *teams, rounds=rounds)
        response = client.get(page)
        refused = client.post(page)

    assert reason in response.text
    assert "Draw every preliminary round</button>" not in response.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_page_says_that_there_are_no_preliminary_rounds_to_draw() -> None:
    """The only one was deleted."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/rounds/1/delete")
        page = client.get("/tournaments/schools/preliminary-draw")

    assert "There are no preliminary rounds." in page.text


def test_page_names_the_teams_that_miss_a_round_drawn_in_advance() -> None:
    """Nobody could meet them in it."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Zagreb", rounds=3)
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"teams": [{"team_id": 3, "is_available": False}]},
        )
        page = client.get("/tournaments/schools/preliminary-draw")

    assert "Only available for some of the rounds: Zagreb." in page.text


def test_odd_number_of_teams_is_not_short_of_one_if_every_team_misses_a_round() -> None:
    """Every round is drawn at once, so each of the three teams meets the others."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Zagreb", rounds=3)
        page = client.get("/tournaments/schools/availability/teams")

    assert page.text.count("<td>3</td>") == 3


def test_page_says_when_teams_are_drawn_without_seeding_groups() -> None:
    """Somebody might have forgotten them."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        without_groups = client.get("/tournaments/schools/preliminary-draw")
        client.post(
            "/tournaments/schools/teams/2/seeding-group",
            data={"seeding_group": "a"},
        )
        with_one_group = client.get("/tournaments/schools/preliminary-draw")

    assert "so the draw will be by lot" in without_groups.text
    assert "though other teams have one: Manchester." in with_one_group.text


def test_draw_warns_that_the_seeding_groups_are_uneven() -> None:
    """Two teams in the same group are easy to miss, and can still be drawn."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        for team_id in [1, 2]:
            client.post(
                f"/tournaments/schools/teams/{team_id}/seeding-group",
                data={"seeding_group": "a"},
            )
        in_advance = client.get("/tournaments/schools/preliminary-draw")
        _choose_round_by_round_draws(client)
        round_by_round = client.get("/tournaments/schools/rounds/1")

    assert "2 in A, 0 in B, 0 in C, and 0 in D." in in_advance.text
    assert "Draw every preliminary round</button>" in in_advance.text
    assert "2 in A, 0 in B, 0 in C, and 0 in D." in round_by_round.text
    assert "Draw Round 1</button>" in round_by_round.text


def test_round_leads_to_drawing_every_round_at_once() -> None:
    """By the rules, a tournament of two teams cannot draw a round alone."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        tournament_page = client.get("/tournaments/schools")
        page = client.get("/tournaments/schools/rounds/1")
        refused = client.post("/tournaments/schools/rounds/1/draw")

    assert "Draw every preliminary round</a>" in tournament_page.text
    assert "Draw Round 1</a>" not in tournament_page.text
    assert "Draw every preliminary round at once</a>" in page.text
    assert "Draw Round 1</button>" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_round_is_drawn_alone_if_the_tournament_chose_that() -> None:
    """The page for every round has nothing to offer, before or after the draw."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        _choose_round_by_round_draws(client)
        tournament_page = client.get("/tournaments/schools")
        round_page = client.get("/tournaments/schools/rounds/1")
        before = client.get("/tournaments/schools/preliminary-draw")
        client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
        after = client.get("/tournaments/schools/preliminary-draw")

    assert "Draw Round 1</a>" in tournament_page.text
    assert "Draw every preliminary round" not in tournament_page.text
    assert "Draw Round 1</button>" in round_page.text
    assert "draws each round on its own" in before.text
    assert "draws each round on its own" in after.text


def test_round_names_the_teams_without_a_seeding_group() -> None:
    """It can only be drawn once every team has one, or none has."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        _choose_round_by_round_draws(client)
        client.post(
            "/tournaments/schools/teams/2/seeding-group",
            data={"seeding_group": "a"},
        )
        page = client.get("/tournaments/schools/rounds/1")

    assert "though others have one: Manchester." in page.text
    assert "Draw Round 1</button>" not in page.text


def test_second_round_does_not_wait_for_the_results_of_the_first() -> None:
    """Both are drawn from the seeding groups, and the third is power-paired."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=3)
        _choose_round_by_round_draws(client)
        client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
        second = client.get("/tournaments/schools/rounds/2")
        third = client.get("/tournaments/schools/rounds/3")

    assert "Draw Round 2</button>" in second.text
    assert "Round 1 has to be finished first." in third.text


def test_draw_is_kept_while_a_later_round_is_drawn_from_it() -> None:
    """The page says which one, and does not offer to delete the draw."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=2)
        _choose_round_by_round_draws(client)
        client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
        client.post("/tournaments/schools/rounds/2/draw").raise_for_status()
        page = client.get("/tournaments/schools/rounds/1")

    assert "cannot be deleted while Round 2 is drawn" in page.text
    assert "Delete this draw</button>" not in page.text


def test_draw_method_is_kept_once_a_round_is_drawn() -> None:
    """The refused choice stays on the page."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=2)
        _choose_round_by_round_draws(client)
        client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
        response = client.post(
            "/tournaments/schools/regulations",
            data={"draw_method": "in_advance", "ballot_count": "every_ballot"},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "already drawn in another way" in response.text
    assert '<option value="in_advance" selected>' in response.text


def test_preparation_of_a_round_can_be_changed() -> None:
    """Round 1 is prepared by the rules."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        page = client.post(
            "/tournaments/schools/rounds/1/preparation",
            data={"preparation_choice": "impromptu"},
        )

    assert '<option value="impromptu" selected>' in page.text


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("smallest-panels", id="every round"),
        pytest.param("rounds/1/smallest-panel", id="one round"),
    ],
)
def test_panels_cannot_have_an_even_number_of_judges(path: str) -> None:
    """The browser only steps through odd numbers, but an old page might not."""
    with http_client() as client:
        _add_teams(client, rounds=1)
        response = client.post(
            f"/tournaments/schools/{path}",
            data={"smallest_panel": 4},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT


def test_panel_that_needs_more_judges_is_pointed_out() -> None:
    """One judge is only enough once the round asks for no more."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        _add_chair(client)
        before = client.get("/tournaments/schools/rounds/1")
        panels = client.get("/tournaments/schools/rounds/1/draw/judges")
        after = client.post(
            "/tournaments/schools/rounds/1/smallest-panel",
            data={"smallest_panel": 1},
        )

    assert "1 panel needs more judges." in before.text
    assert "Room 3.204: 1 judge with a vote on a panel of 3" in panels.text
    assert "more judges" not in after.text


def test_judge_who_gave_a_ballot_is_not_offered_another_role() -> None:
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        _add_chair(client)
        before = client.get("/tournaments/schools/rounds/1/draw/judges")
        client.post(
            "/tournaments/schools/debates/1/wsdc-result",
            data=_fill_in_ballot(client),
        ).raise_for_status()
        after = client.get("/tournaments/schools/rounds/1/draw/judges")
        refused = client.post(
            "/tournaments/schools/debates/1/judges/1/role",
            data={"role": "trainee"},
        )

    assert "Make Dorothy Hodgkin trainee" in before.text
    assert "Make Dorothy Hodgkin trainee" not in after.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_panels_are_made_larger_in_every_round_without_results() -> None:
    """Round 1 has been held, so its panels stay as they were."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Zagreb", rounds=3)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        [debate] = client.get(
            "/api/v1/debates", params={"tournament_id": 1, "round_id": 1}
        ).json()
        client.post(
            f"/tournaments/schools/debates/{debate['id']}/wsdc-result/walkover",
            data={"revision": 0, "absent": debate["team_ids"]["opposition"]},
        ).raise_for_status()
        client.post(
            "/tournaments/schools/smallest-panels",
            data={"smallest_panel": 5},
        ).raise_for_status()
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert [round_["smallest_panel"] for round_ in rounds] == [3, 5, 5]


def _close_the_room_of_debate_1(client: TestClient) -> None:
    """Draw two debates, and close a room after a walkover that was a mistake."""
    _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb", rounds=1)
    client.post("/tournaments/schools/rooms", data={"names": "Room 4.209"})
    client.post("/tournaments/schools/preliminary-draw").raise_for_status()
    debate = client.get("/api/v1/debates/1").json()
    client.post(
        "/tournaments/schools/debates/1/wsdc-result/walkover",
        data={"revision": 0, "absent": debate["team_ids"]["opposition"]},
    ).raise_for_status()
    client.patch(
        "/api/v1/rounds/1/availability",
        json={"rooms": [{"room_id": debate["room_id"], "is_available": False}]},
    ).raise_for_status()
    client.post(
        "/tournaments/schools/debates/1/result/delete",
        data={"revision": 1},
    ).raise_for_status()


def test_round_says_that_the_room_of_a_debate_is_not_available() -> None:
    """The debate is still to be held, so it has to move."""
    with http_client() as client:
        _close_the_room_of_debate_1(client)
        page = client.get("/tournaments/schools/rounds/1")

    assert page.text.count("(not available, ") == 1


def test_debate_does_not_swap_a_room_that_is_not_available() -> None:
    """The other debate would have nowhere to be held."""
    with http_client() as client:
        _close_the_room_of_debate_1(client)
        page = client.get("/tournaments/schools/debates/1/room")

    assert "There is no other room for Round 1." in page.text
    assert "Swap rooms with another debate" not in page.text


def test_team_is_withdrawn_and_put_back_from_its_page() -> None:
    """Its debate takes no result in between, so no page offers to enter one."""
    withdrawal = "/tournaments/schools/teams/1/withdrawal"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        client.post(withdrawal, data={"round_id": 1})
        withdrawn = client.get("/tournaments/schools/rounds/1")
        result_page = client.get("/tournaments/schools/debates/1/wsdc-result")
        client.post(f"{withdrawal}/delete")
        put_back = client.get("/tournaments/schools/rounds/1")

    assert "Manchester: withdrew" in withdrawn.text
    assert "Zagreb: opponent withdrew" in withdrawn.text
    assert "Enter result</a>" not in withdrawn.text
    assert result_page.status_code == http.HTTPStatus.NOT_FOUND
    assert "Enter result</a>" in put_back.text


def test_standings_say_which_forfeits_are_still_to_count() -> None:
    """Manchester left before it met Zagreb and Imperial, who are still to debate."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", "Imperial", rounds=3)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        client.post(
            "/tournaments/schools/teams/1/withdrawal",
            data={"round_id": 1},
        ).raise_for_status()
        page = client.get("/tournaments/schools/team-standings")

    assert page.text.count("<td>0 (forfeits still to count: 1)</td>") == 2


def test_team_cannot_miss_a_debate_that_was_held() -> None:
    """Its page no longer offers a round to miss, but an old page might."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        ).raise_for_status()
        page = client.get("/tournaments/schools/teams/1")
        refused = client.post(
            "/tournaments/schools/teams/1/withdrawal",
            data={"round_id": 1},
        )

    assert "Withdraw team</button>" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_preliminary_rounds_stay_as_they_are_once_a_final_is_drawn() -> None:
    """A team left each debate, and the final is between the two that stayed."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb", rounds=1)
        client.post("/tournaments/schools/rooms", data={"names": "Room 4.209"})
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        first = client.get("/api/v1/debates/1").json()["team_ids"]
        second = client.get("/api/v1/debates/2").json()["team_ids"]
        left = f"/tournaments/schools/teams/{first['opposition']}"
        also_left = f"/tournaments/schools/teams/{second['opposition']}"
        client.post(f"{left}/withdrawal", data={"round_id": 1})
        client.post(f"{also_left}/withdrawal", data={"round_id": 1})
        _make_open_break(client, [first["proposition"], second["proposition"]])
        _draw_open_final(client)
        draw_page = client.get("/tournaments/schools/preliminary-draw")
        team_page = client.get(left)
        put_back = client.post(f"{left}/withdrawal/delete")

    assert "cannot be deleted while an elimination round is drawn" in draw_page.text
    assert "cannot be put back while an elimination round is drawn" in team_page.text
    assert "Put team back</button>" not in team_page.text
    assert put_back.status_code == http.HTTPStatus.CONFLICT


def test_team_page_says_that_a_debate_has_no_room_to_come_back_to() -> None:
    """The team cannot be put back, nor leave a round later than it did."""
    withdrawal = "/tournaments/schools/teams/1/withdrawal"
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=2)
        _choose_round_by_round_draws(client)
        client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
        client.post(withdrawal, data={"round_id": 1}).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        ).raise_for_status()
        put_back = client.post(f"{withdrawal}/delete")
        left_later = client.post(withdrawal, data={"round_id": 2})

    assert "so 1 more must be available first" in put_back.text
    assert "so 1 more must be available first" in left_later.text


def test_judge_of_a_forfeited_debate_can_join_another() -> None:
    """The judge was on debate 1 before one of its teams withdrew."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb", rounds=1)
        client.post("/tournaments/schools/rooms", data={"names": "Room 4.209"})
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        _add_chair(client)
        team_id = client.get("/api/v1/debates/1").json()["team_ids"]["proposition"]
        client.post(
            f"/tournaments/schools/teams/{team_id}/withdrawal",
            data={"round_id": 1},
        ).raise_for_status()
        page = client.get("/tournaments/schools/rounds/1/draw/judges")
        client.post(
            "/tournaments/schools/debates/2/judges",
            data={"judge_id": 1, "role": "chair"},
        ).raise_for_status()
        [judge] = client.get("/api/v1/rounds/1/draw/judges").json()

    assert '<option value="1">Dorothy Hodgkin' in page.text
    assert judge["place"]["debate_id"] == 2


def test_announced_debate_that_is_forfeited_is_listed_as_called_off() -> None:
    """Its teams and judges were told to go to its room."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        [debate] = client.get("/api/v1/debates", params={"tournament_id": 1}).json()
        client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": 1,
                        "room_name": "Room 3.204",
                        "team_ids": debate["team_ids"],
                        "judges": [],
                    },
                ],
            },
        ).raise_for_status()
        client.post("/tournaments/schools/teams/1/withdrawal", data={"round_id": 1})
        page = client.get("/tournaments/schools/rounds/1")

    _, to_announce = page.text.split("Changes to announce")
    assert "Called off" in to_announce
    assert "Zagreb" in to_announce


def test_called_off_debate_is_listed_with_the_teams_of_then_and_now() -> None:
    """One team was told to go to it, and the other has its place there now."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", "Imperial", "Oxford", rounds=1)
        client.post("/tournaments/schools/rooms", data={"names": "Room 4.209"})
        _choose_round_by_round_draws(client)
        [first, second] = client.post("/api/v1/rounds/1/draw").json()
        room_names = {1: "Room 3.204", 2: "Room 4.209"}
        client.put(
            "/api/v1/rounds/1/draw/announcement",
            json={
                "debates": [
                    {
                        "debate_id": debate["id"],
                        "room_name": room_names[debate["room_id"]],
                        "team_ids": debate["team_ids"],
                        "judges": [],
                    }
                    for debate in (first, second)
                ],
            },
        ).raise_for_status()
        moved_out = first["team_ids"]["proposition"]
        moved_in = second["team_ids"]["proposition"]
        client.put(
            f"/api/v1/teams/{first['team_ids']['opposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={
                "debates": [
                    {
                        "debate_id": first["id"],
                        "revision": 1,
                        "team_ids": first["team_ids"] | {"proposition": moved_in},
                    },
                    {
                        "debate_id": second["id"],
                        "revision": 0,
                        "team_ids": second["team_ids"] | {"proposition": moved_out},
                    },
                ],
            },
        ).raise_for_status()
        page = client.get("/tournaments/schools/rounds/1")

    names = {1: "Manchester", 2: "Zagreb", 3: "Imperial", 4: "Oxford"}
    before, after = page.text.split("Called off")
    [*_, announced] = before.split("<tr>")
    [now, *_] = after.split("</tr>")
    assert names[moved_out] in announced
    assert names[moved_in] not in announced
    assert names[moved_in] in now
    assert names[moved_out] not in now


def test_draw_page_sends_nobody_to_a_forfeited_debate() -> None:
    """The team whose opponent withdrew has to know that it has no debate."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        client.post("/tournaments/schools/teams/1/withdrawal", data={"round_id": 1})
        page = client.get("/tournaments/schools/rounds/1/draw")

    assert "Zagreb, as its opponent has withdrawn" in page.text
    assert "Room 3.204" not in page.text


def test_standings_show_averages_with_replies_on_their_own_page() -> None:
    """A reply is marked out of half as much as another speech."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        _add_chair(client)
        client.post(
            "/tournaments/schools/debates/1/wsdc-result",
            data=_fill_in_ballot(client),
        ).raise_for_status()
        teams = client.get("/tournaments/schools/team-standings")
        speakers = client.get("/tournaments/schools/speaker-standings")
        replies = client.get("/tournaments/schools/reply-standings")

    assert "Average team score" in teams.text
    assert "252.00" in teams.text
    assert "72.00" in speakers.text
    assert "36.00" in replies.text
    assert "36.00" not in speakers.text


def test_break_page_says_that_a_team_had_too_many_substitute_speeches() -> None:
    """One speaker gave all three main speeches for Manchester."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        _add_chair(client)
        form = _fill_in_ballot(client) | {
            "speakers.1.gave.second": 1,
            "speakers.1.in_place_of.second": 2,
            "speakers.1.gave.third": 1,
            "speakers.1.in_place_of.third": 3,
        }
        client.post(
            "/tournaments/schools/debates/1/wsdc-result",
            data=form,
        ).raise_for_status()
        _add_open_break(client, size=2)
        page = client.get("/tournaments/schools/breaks/1")

    assert page.text.count("No, too many substitute speeches") == 1


def test_break_page_says_that_a_team_withdrew() -> None:
    """The team that it was due to meet can still break."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        client.post(
            "/tournaments/schools/teams/1/withdrawal",
            data={"round_id": 1},
        ).raise_for_status()
        _add_open_break(client, size=2)
        page = client.get("/tournaments/schools/breaks/1")

    assert page.text.count("No, withdrew from the tournament") == 1


def test_break_has_to_be_of_at_least_two_teams() -> None:
    """A break of one team would have nobody to debate."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb", rounds=1)
        response = _add_open_break(client, size=1)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "A break has to be of at least 2 teams." in response.text


def test_british_parliamentary_tournament_does_not_have_these_pages() -> None:
    """Its rounds are drawn one at a time, and nobody gives a reply."""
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
        tournament = client.get("/tournaments/iv")
        draw = client.get("/tournaments/iv/preliminary-draw")
        replies = client.get("/tournaments/iv/reply-standings")

    assert "preliminary-draw" not in tournament.text
    assert draw.status_code == http.HTTPStatus.NOT_FOUND
    assert replies.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("path", "form"),
    [
        pytest.param(
            "/tournaments/iv/teams/1/seeding-group",
            {"seeding_group": "a"},
            id="seeding group",
        ),
        pytest.param(
            "/tournaments/iv/rounds/1/preparation",
            {"preparation_choice": "prepared"},
            id="preparation",
        ),
    ],
)
def test_british_parliamentary_has_no_seeded_or_prepared_rounds(
    path: str,
    form: dict[str, str],
) -> None:
    """The pages do not offer these."""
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
        client.post("/api/v1/teams", json={"name": "Imperial A", "tournament_id": 1})
        response = client.post(path, data=form)

    assert response.status_code == http.HTTPStatus.CONFLICT
