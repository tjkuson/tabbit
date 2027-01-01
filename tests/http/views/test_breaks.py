import html
import http
import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_level_teams(client: TestClient, *teams: str) -> None:
    """Add a tournament with no rounds, so that these teams are all level."""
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


def _finish_round(client: TestClient) -> None:
    """Add a tournament whose only round ranks four teams in the order they joined."""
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
    speeches = {
        1: [{"speaker_id": 1, "points": 80}, {"speaker_id": 2, "points": 80}],
        2: [{"speaker_id": 3, "points": 78}, {"speaker_id": 4, "points": 78}],
        3: [{"speaker_id": 5, "points": 76}, {"speaker_id": 6, "points": 76}],
        4: [{"speaker_id": 7, "points": 74}, {"speaker_id": 8, "points": 74}],
    }
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    positions = {team_id: position for position, team_id in team_ids.items()}
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [positions[team_id] for team_id in speeches],
            "speeches": {
                position: speeches[team_id] for position, team_id in team_ids.items()
            },
        },
    )


def _add_open_break(client: TestClient, size: int) -> None:
    client.post(
        "/tournaments/iv/breaks",
        data={
            "name": "Open",
            "sequence": 1,
            "size": size,
            "multiple_breaks": "allowed",
            "eligible_teams": "every_team",
        },
    )


def _make_break(
    client: TestClient, category_id: int, order: list[int]
) -> httpx2.Response:
    """Make a break of four with the teams in this order, wherever they are level."""
    choice = {"team_ids": order[:4], "ties": [order]}
    return client.post(
        f"/tournaments/iv/breaks/{category_id}/break",
        data={"choice": json.dumps(choice)},
    )


def test_pro_am_break_is_for_teams_with_some_tagged_speakers() -> None:
    """A team can break if some of its speakers, but not all, have a ticked tag."""
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A")
        client.post("/tournaments/iv/tags", data={"name": "Novice"})
        for speaker_id in (1, 2, 3):
            client.post(
                "/tournaments/iv/tags/1/speakers",
                data={"speaker_id": speaker_id},
            )
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Pro-Am",
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "only_some",
                "tag_ids": [1],
            },
        )
        category = client.get("/tournaments/iv/breaks/1")

    assert "/tournaments/iv/teams/1" not in category.text
    assert "/tournaments/iv/teams/2" in category.text
    assert "/tournaments/iv/teams/3" not in category.text


def test_categories_are_listed_with_who_is_eligible_for_each() -> None:
    """The list puts each category's rule in words, naming the tags that it counts."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        client.post("/tournaments/iv/tags", data={"name": "Novice"})
        for sequence, name, eligible_teams, tag_id in (
            (2, "ESL", "every", 1),
            (3, "Pro-Am", "only_some", 2),
        ):
            client.post(
                "/tournaments/iv/breaks",
                data={
                    "name": name,
                    "sequence": sequence,
                    "size": 4,
                    "multiple_breaks": "allowed",
                    "eligible_teams": eligible_teams,
                    "tag_ids": [tag_id],
                },
            )
        categories = client.get("/tournaments/iv/breaks")

    assert "<td>Every team</td>" in categories.text
    assert "<td>Every speaker is ESL</td>" in categories.text
    assert "<td>Some speakers, but not all, are Novice</td>" in categories.text


@pytest.mark.parametrize(
    ("fields", "advice"),
    [
        ({"name": "ESL", "sequence": 2, "size": 5}, "A break cannot be of 5 teams."),
        ({"name": "Open", "sequence": 2, "size": 4}, "There is already a break"),
        ({"name": "ESL", "sequence": 1, "size": 4}, "is already number 1."),
        (
            {"name": "ESL", "sequence": 2, "size": 4, "eligible_teams": "every"},
            "Tick at least one tag",
        ),
    ],
)
def test_unusable_category_is_refused(fields: dict[str, str], advice: str) -> None:
    """A category with a size, name, place, or rule that cannot be used says why."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        refused = client.post(
            "/tournaments/iv/breaks",
            data={
                "multiple_breaks": "allowed",
                "eligible_teams": "every_team",
                **fields,
            },
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert advice in refused.text


def test_category_is_changed() -> None:
    """A category's page shows its new name."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        response = client.post(
            "/tournaments/iv/breaks/1",
            data={
                "name": "Main",
                "sequence": 1,
                "size": 8,
                "multiple_breaks": "allowed",
                "eligible_teams": "every_team",
            },
        )

    assert "<h1>Main break</h1>" in response.text
    assert "A break of 8 has 2 rounds." in response.text


def test_size_is_fixed_once_the_break_is_made() -> None:
    """A category whose break has been made cannot take another size."""
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        refused = client.post(
            "/tournaments/iv/breaks/1",
            data={
                "name": "Open",
                "sequence": 1,
                "size": 8,
                "multiple_breaks": "allowed",
                "eligible_teams": "every_team",
            },
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "The break has been made, so its size cannot change." in refused.text


def test_category_is_deleted() -> None:
    """A deleted category leaves the list."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        response = client.post("/tournaments/iv/breaks/1/delete")

    assert "/tournaments/iv/breaks/1" not in response.text


def test_break_follows_the_standings() -> None:
    """The page proposes who breaks, and refuses anybody else."""
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        page = client.get("/tournaments/iv/breaks/1")
        refused = _make_break(client, 1, [4, 3, 2, 1])
        made = _make_break(client, 1, [1, 2, 3, 4])

    assert "<h3>Proposed break</h3>" in page.text
    assert "Check who breaks" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "The standings give another break since you opened the page." in refused.text
    assert "Proposed break" in refused.text
    assert "Make the break" not in made.text


def test_level_teams_break_in_the_order_the_director_chooses() -> None:
    """The page asks for the order of level teams, and then says who breaks."""
    category = "/tournaments/iv/breaks/1"
    with http_client() as client:
        _add_level_teams(
            client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A", "Zagreb B"
        )
        _add_open_break(client, size=4)
        undecided = client.get(category)
        repeated = client.get(category, params={"order": [4, 4, 2, 1, 5]})
        decided = client.get(category, params={"order": [4, 3, 2, 1, 5]})
        made = _make_break(client, 1, [4, 3, 2, 1, 5])
        page = client.get(category)

    assert "Teams level at rank 1</legend>" in undecided.text
    assert undecided.text.count("Choose between the level teams") == 5
    assert "Make the break" not in undecided.text
    assert "Each of the level teams needs a place of its own." in repeated.text
    assert "Make the break" not in repeated.text
    assert '{"team_ids":[4,3,2,1],"ties":[[4,3,2,1,5]]}' in html.unescape(decided.text)
    assert "Make the break</button>" in decided.text
    assert made.status_code == http.HTTPStatus.OK
    assert "Choose between the level teams" not in page.text
    assert "New break" not in page.text


def test_director_can_choose_another_order_for_level_teams() -> None:
    """Until then, the page has the order that the break was made with."""
    category = "/tournaments/iv/breaks/1"
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        _add_open_break(client, size=4)
        made = _make_break(client, 1, [4, 3, 2, 1])
        changed = client.get(category, params={"order": [1, 2, 3, 4]})

    first_place = made.text.index('<select id="place-1"')
    second_place = made.text.index('<select id="place-2"')
    zagreb_chosen = made.text.index('<option value="4" selected>')
    assert first_place < zagreb_chosen < second_place
    assert "<h3>New break</h3>" in changed.text
    assert "Make the break again</button>" in changed.text


def test_break_waits_for_the_preliminary_rounds() -> None:
    """A break cannot be made while a preliminary round has results to come."""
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
        _add_open_break(client, size=4)
        page = client.get("/tournaments/iv/breaks/1")
        refused = _make_break(client, 1, [1, 2, 3, 4])

    assert "has to be finished first" in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_break_needs_enough_teams() -> None:
    """A category with fewer teams than its size says how many can break."""
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        _add_open_break(client, size=8)
        page = client.get("/tournaments/iv/breaks/1")

    assert "4 teams can break, but the break is of 8." in page.text


def test_exclusive_break_waits_for_the_earlier_one() -> None:
    """A category that forbids multiple breaks is made after the one before it."""
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        _add_open_break(client, size=4)
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Plate",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        )
        page = client.get("/tournaments/iv/breaks/2")
        refused = _make_break(client, 2, [1, 2, 3, 4])

    assert "The break of every earlier category has to be made first." in page.text
    assert "Make the break" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_exclusive_break_passes_over_teams_that_broke_earlier() -> None:
    """A team in an earlier break is listed, but does not count towards this one."""
    with http_client() as client:
        _add_level_teams(
            client,
            "Manchester A",
            "Imperial A",
            "Oxford A",
            "Zagreb A",
            "Manchester B",
        )
        _add_open_break(client, size=4)
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Plate",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        )
        _make_break(client, 1, [1, 2, 3, 4, 5])
        page = client.get("/tournaments/iv/breaks/2")

    assert page.text.count("<td>No, breaks in Open</td>") == 4
    assert "1 team can break, but the break is of 4." in page.text


def test_break_names_a_team_that_is_in_a_later_break_that_is_drawn() -> None:
    """The page names the team that a drawn, later break keeps out of this one."""
    with http_client() as client:
        _add_level_teams(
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
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        _add_open_break(client, size=4)
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Plate",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        )
        _make_break(client, 1, [1, 2, 3, 4, 5, 6, 7, 8])
        _make_break(client, 2, [5, 6, 7, 8])
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Plate final"},
        )
        client.post("/tournaments/iv/breaks/2/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/rounds/2/draw")
        refused = _make_break(client, 1, [1, 2, 3, 5, 4, 6, 7, 8])

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "forbids multiple breaks: Manchester B." in refused.text


def test_exclusive_break_is_not_drawn_before_an_earlier_break_is_made() -> None:
    """Its teams could otherwise go on to break in the earlier category as well."""
    with http_client() as client:
        _add_level_teams(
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
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        _add_open_break(client, size=4)
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "Plate",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        )
        _make_break(client, 1, [1, 2, 3, 4, 5, 6, 7, 8]).raise_for_status()
        _make_break(client, 2, [5, 6, 7, 8]).raise_for_status()
        client.post("/tournaments/iv/breaks/1/break/delete")
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Plate final"},
        )
        client.post("/tournaments/iv/breaks/2/rounds", data={"round_ids": [2]})
        page = client.get("/tournaments/iv/rounds/2")
        refused = client.post("/tournaments/iv/rounds/2/draw")

    assert "cannot be drawn, because an earlier break has not been made." in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_exclusive_break_is_not_drawn_while_an_earlier_break_is_out_of_date() -> None:
    """Imperial B is in the ESL break, but it would break in the Open now."""
    esl_final = "/tournaments/iv/rounds/2"
    with http_client() as client:
        _add_level_teams(
            client,
            "Manchester A",
            "Imperial A",
            "Oxford A",
            "Zagreb A",
            "Manchester B",
            "Imperial B",
            "Oxford B",
            "Zagreb B",
            "Belgrade A",
        )
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        _add_open_break(client, size=4)
        client.post(
            "/tournaments/iv/breaks",
            data={
                "name": "ESL",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        )
        _make_break(client, 1, [1, 2, 3, 4, 5, 6, 7, 8, 9]).raise_for_status()
        _make_break(client, 2, [5, 6, 7, 8, 9]).raise_for_status()
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "ESL final"},
        )
        client.post("/tournaments/iv/breaks/2/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/breaks/1/excluded-teams", data={"team_id": 1})
        page = client.get(esl_final)
        refused = client.post(f"{esl_final}/draw")
        kept = client.post(
            f"{esl_final}/draw",
            data={"kept_breaks": '{"break_category_id":1,"team_ids":[1,2,3,4]}'},
        )

    assert "The Open break (Manchester A, Imperial A, Oxford A, Zagreb A)" in page.text
    assert "The ESL break" not in page.text
    assert "Draw ESL final with the break as made" in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Enter result" in kept.text


def test_break_does_not_decide_between_teams_that_have_become_level() -> None:
    """Its only round separated them, and is deleted after the break is made."""
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4]).raise_for_status()
        client.delete(
            "/api/v1/debates/1/result",
            params={"revision": 1},
        ).raise_for_status()
        client.delete("/api/v1/rounds/1/draw").raise_for_status()
        client.delete("/api/v1/rounds/1").raise_for_status()
        page = client.get("/tournaments/iv/breaks/1")

    assert "This break no longer follows the standings" in page.text
    assert page.text.count("Choose between the level teams") == 4


def test_made_break_is_pointed_out_when_a_team_is_excluded() -> None:
    """A break with a team that can no longer break warns until the team is back."""
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        excluded = client.post(
            "/tournaments/iv/breaks/1/excluded-teams",
            data={"team_id": 1},
        )
        back_in = client.post("/tournaments/iv/breaks/1/excluded-teams/1/delete")

    assert (
        "This break no longer follows the standings and the tournament's rules."
        in excluded.text
    )
    assert "Manchester A</a> (can no longer break here)" in excluded.text
    assert "<td>No, excluded</td>" in excluded.text
    assert "Include Manchester A" in excluded.text
    assert (
        "This break no longer follows the standings and the tournament's rules."
        not in back_in.text
    )


def test_break_that_a_corrected_result_has_overtaken_is_drawn_if_it_stands() -> None:
    """The director may have announced it. An older page did not say so."""
    kept_break = '{"break_category_id":1,"team_ids":[1,2,3,4]}'
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        speeches = {
            2: [{"speaker_id": 3, "points": 78}, {"speaker_id": 4, "points": 78}],
            3: [{"speaker_id": 5, "points": 76}, {"speaker_id": 6, "points": 76}],
            4: [{"speaker_id": 7, "points": 74}, {"speaker_id": 8, "points": 74}],
            1: [{"speaker_id": 1, "points": 70}, {"speaker_id": 2, "points": 70}],
        }
        team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
        positions = {team_id: position for position, team_id in team_ids.items()}
        client.put(
            "/api/v1/debates/1/result",
            json={
                "type": "british_parliamentary_preliminary",
                "revision": 1,
                "ranking": [positions[team_id] for team_id in speeches],
                "speeches": {
                    position: speeches[team_id]
                    for position, team_id in team_ids.items()
                },
            },
        ).raise_for_status()
        refused = client.post("/tournaments/iv/rounds/2/draw")
        drawn = client.post(
            "/tournaments/iv/rounds/2/draw",
            data={"kept_breaks": kept_break},
        )

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert (
        "The Open break (Manchester A, Imperial A, Oxford A, Zagreb A) no longer "
        "follows the standings and the tournament's rules"
    ) in refused.text
    assert f'name="kept_breaks" value="{kept_break}"' in html.unescape(refused.text)
    assert "Draw Final with the break as made" in refused.text
    assert "Enter result" in drawn.text


@pytest.mark.parametrize(
    "team_id",
    [
        pytest.param(1, id="breaks"),
        pytest.param(5, id="was in a tie for the last place"),
    ],
)
def test_team_that_a_break_names_keeps_its_kind(team_id: int) -> None:
    """Its page does not offer to make it a swing team, which could not break."""
    team = f"/tournaments/iv/teams/{team_id}"
    with http_client() as client:
        _add_level_teams(
            client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A", "Zagreb B"
        )
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4, 5])
        page = client.get(team)
        refused = client.post(f"{team}/kind", data={"kind": "swing"})

    assert "Save kind" not in page.text
    assert "Delete Zagreb B" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_break_is_deleted() -> None:
    """A deleted break can be made afresh."""
    with http_client() as client:
        _finish_round(client)
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        response = client.post("/tournaments/iv/breaks/1/break/delete")

    assert "Make the break</button>" in response.text


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/tournaments/iv/breaks/1/delete", {}),
        ("/tournaments/iv/breaks/1/rounds", {"round_ids": []}),
        ("/tournaments/iv/breaks/1/break", {"choice": '{"team_ids": [], "ties": []}'}),
        ("/tournaments/iv/breaks/1/break/delete", {}),
    ],
)
def test_drawn_break_is_kept(path: str, fields: dict[str, object]) -> None:
    """A break whose first round is drawn keeps its teams, its rounds, and itself."""
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/rounds/2/draw")
        refused = client.post(path, data=fields)
        page = client.get("/tournaments/iv/breaks/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "/tournaments/iv/rounds/2" in page.text
    assert "/tournaments/iv/teams/1" in page.text


def test_category_is_not_offered_a_round_that_is_drawn() -> None:
    """A round that another category has drawn cannot take a category's teams."""
    with http_client() as client:
        _add_level_teams(client, "Manchester A", "Imperial A", "Oxford A", "Zagreb A")
        client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
        _add_open_break(client, size=4)
        _make_break(client, 1, [1, 2, 3, 4])
        client.post(
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        client.post("/tournaments/iv/breaks/1/rounds", data={"round_ids": [2]})
        client.post("/tournaments/iv/rounds/2/draw")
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
        page = client.get("/tournaments/iv/breaks/2")

    assert "There is no elimination round to choose." in page.text
    assert "Save the rounds" not in page.text


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        (
            "/tournaments/iv/breaks",
            {
                "name": "ESL",
                "sequence": 2,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "every",
                "tag_ids": [1],
            },
        ),
        (
            "/tournaments/iv/breaks/1",
            {
                "name": "Open",
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligible_teams": "every",
                "tag_ids": [1],
            },
        ),
        ("/tournaments/iv/breaks/1/rounds", {"round_ids": [1]}),
        ("/tournaments/iv/breaks/1/excluded-teams", {"team_id": 1}),
        ("/tournaments/iv/judge-break", {"judge_ids": [1]}),
    ],
)
def test_form_that_names_something_deleted_is_refused(
    path: str,
    fields: dict[str, object],
) -> None:
    """A page that was open while a tag, round, team, or judge went cannot use it."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        refused = client.post(path, data=fields)

    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_judge_break_shows_scores_as_they_are_after_the_preliminary_rounds() -> None:
    """A change after the final comes too late to decide who breaks."""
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
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Emmeline Pankhurst",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 5,
            },
        )
        client.put("/api/v1/judges/1/score-changes/1", json={"score": 8})
        client.put("/api/v1/judges/1/score-changes/2", json={"score": 2})
        page = client.get("/tournaments/iv/judge-break")

    assert "Emmeline Pankhurst (chair, score 8)" in page.text


def test_judges_with_the_same_name_are_told_apart_by_institution() -> None:
    """The judge break is chosen from boxes that say where each judge is from."""
    with http_client() as client:
        _add_level_teams(client)
        client.post(
            "/tournaments/iv/institutions",
            data={"names": "Manchester\nZagreb"},
        )
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "1",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "2",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
        page = client.get("/tournaments/iv/judge-break")

    assert "Mary Somerville (Manchester, chair, score 8)" in page.text
    assert "Mary Somerville (Zagreb, chair, score 8)" in page.text
    assert "No judge is in the judge break, so every judge can judge" in page.text


def test_judge_break_decides_who_judges_the_elimination_rounds() -> None:
    """Every judge can judge an elimination round until some are in the judge break."""
    with http_client() as client:
        _add_level_teams(client)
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
            "/tournaments/iv/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        )
        without_break = client.get("/tournaments/iv/rounds/2")
        judge_break = client.post(
            "/tournaments/iv/judge-break",
            data={"judge_ids": [2]},
        )
        with_break = client.get("/tournaments/iv/rounds/2")

    assert "2 judges</a> and" in without_break.text
    assert "so every judge can judge." in without_break.text
    assert judge_break.text.count(" checked") == 1
    assert "1 judge</a> and" in with_break.text


def test_category_is_only_found_in_its_own_tournament() -> None:
    """A category has no page under another tournament."""
    with http_client() as client:
        _add_level_teams(client)
        _add_open_break(client, size=4)
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagreb",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.get("/tournaments/zagreb/breaks/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
