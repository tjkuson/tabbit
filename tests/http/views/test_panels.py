import html
import http
import json

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_round(client: TestClient) -> None:
    """Draw one debate, which is in Room 3.204, and add three judges."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    client.post("/tournaments/iv/institutions", data={"names": "Manchester\nImperial"})
    client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
    for team, speaker, institution_id in (
        ("Manchester A", "Alan Turing", "1"),
        ("Imperial A", "Ada Lovelace", "2"),
        ("Oxford A", "Dorothy Hodgkin", "none"),
        ("Zagreb A", "Milka Trnina", "none"),
    ):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": [speaker, "Rosalind Franklin"],
                "institution_ids": [institution_id, "none"],
            },
        )
    for judge, institution_id, highest_role in (
        ("Emmeline Pankhurst", "1", "chair"),
        ("Mary Somerville", "none", "panellist"),
        ("Ivana Horvat", "none", "chair"),
    ):
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": judge,
                "institution_id": institution_id,
                "highest_role": highest_role,
                "base_score": 8,
            },
        )
    for kind in ("Coach", "Partner"):
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": kind, "level": "never"},
        )
    client.post("/tournaments/iv/rounds/1/draw").raise_for_status()


def _draw_two_debates(client: TestClient) -> None:
    """Draw two debates and add three judges, who can all chair and have IDs 1 to 3."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    client.post("/tournaments/iv/rooms", data={"names": "Room 3.204\nRoom 4.209"})
    for team in (
        "Manchester A",
        "Manchester B",
        "Imperial A",
        "Imperial B",
        "Oxford A",
        "Oxford B",
        "Zagreb A",
        "Zagreb B",
    ):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Rosalind Franklin"],
                "institution_ids": ["none", "none"],
            },
        )
    for judge in ("Emmeline Pankhurst", "Mary Somerville", "Ivana Horvat"):
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": judge,
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 8,
            },
        )
    client.post("/tournaments/iv/rounds/1/draw").raise_for_status()


def _save_result(client: TestClient, *, debate_id: int) -> None:
    """Save a result that ranks a debate's teams by their position."""
    team_ids = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    speeches = {
        position: [{"speaker_id": team_id * 2, "points": points[position]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        f"/api/v1/debates/{debate_id}/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def test_judge_with_conflicts_is_added_once_they_are_accepted() -> None:
    """The page says each conflict in words, and adds nobody until it is told to."""
    same_institution = (
        '{"type":"with_speaker","speaker_id":1,"level":"never",'
        '"reason":{"type":"same_institution","institution_id":1}}'
    )
    coach = (
        '{"type":"with_speaker","speaker_id":3,"level":"never","reason":'
        '{"type":"judge_institution_conflict","institution_id":2,"kind_id":1}}'
    )
    of_speaker = (
        '{"type":"with_speaker","speaker_id":5,"level":"never","reason":'
        '{"type":"speaker_institution_conflict","institution_id":1,"kind_id":1}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/judges/1/institution-conflicts",
            data={"institution_id": 2, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/teams/3/speakers/5/institution-conflicts",
            data={"institution_id": 1, "kind_id": 1},
        )
        asked = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 1, "role": "chair"},
        )
        waiting = client.get("/tournaments/iv/rounds/1/draw/judges")
        added = client.post(
            "/tournaments/iv/debates/1/judges",
            data={
                "judge_id": 1,
                "role": "chair",
                "accepting": [same_institution, coach, of_speaker],
            },
        )

    manchester = (
        "Emmeline Pankhurst and Alan Turing (Manchester A): both from Manchester"
    )
    imperial = "Emmeline Pankhurst and Ada Lovelace (Imperial A): Coach, Imperial"
    oxford = (
        "Emmeline Pankhurst and Dorothy Hodgkin (Oxford A): "
        "Coach, Manchester, recorded for the speaker"
    )
    assert asked.status_code == http.HTTPStatus.CONFLICT
    assert f"{manchester} (never)" in asked.text
    assert f"{imperial} (never)" in asked.text
    assert f"{oxford} (never)" in asked.text
    assert same_institution in html.unescape(asked.text)
    assert coach in html.unescape(asked.text)
    assert of_speaker in html.unescape(asked.text)
    assert "Emmeline Pankhurst: chair" not in waiting.text
    assert "Emmeline Pankhurst: chair" in added.text
    assert f"Accepted: {manchester} (never)" in added.text
    assert f"Accepted: {imperial} (never)" in added.text
    assert f"Accepted: {oxford} (never)" in added.text


def test_judge_joins_a_judge_they_have_a_conflict_with_once_it_is_accepted() -> None:
    """The page asks about the other judge first, then accepts it for both of them."""
    partner = (
        '{"type":"with_judge","other_judge_id":2,"level":"never",'
        '"reason":{"type":"judge_judge_conflict","kind_id":2}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/judges/3/judge-conflicts",
            data={"other_judge_id": 2, "kind_id": 2},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        asked = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        added = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair", "accepting": [partner]},
        )

    assert asked.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat and Mary Somerville: Partner (never)" in asked.text
    assert partner in html.unescape(asked.text)
    assert "Ivana Horvat: chair" in added.text
    assert "Accepted: Ivana Horvat and Mary Somerville: Partner (never)" in added.text
    assert "Accepted: Mary Somerville and Ivana Horvat: Partner (never)" in added.text


def test_judge_joins_a_judge_who_shares_an_institution_once_it_is_accepted() -> None:
    """Each has a conflict with an institution that nobody in the debate is from."""
    shared = (
        '{"type":"with_judge","other_judge_id":2,"level":"avoid",'
        '"reason":{"type":"shared_institution","institution_id":3}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post("/tournaments/iv/institutions", data={"names": "Oxford"})
        client.post(
            "/tournaments/iv/judges/2/institution-conflicts",
            data={"institution_id": 3, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/judges/3/institution-conflicts",
            data={"institution_id": 3, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        asked = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        added = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair", "accepting": [shared]},
        )

    conflict = "Ivana Horvat and Mary Somerville: both linked to Oxford (avoid)"
    assert asked.status_code == http.HTTPStatus.CONFLICT
    assert conflict in asked.text
    assert shared in html.unescape(asked.text)
    assert "Ivana Horvat: chair" in added.text
    assert f"Accepted: {conflict}" in added.text


def test_judge_is_given_another_role_in_their_debate() -> None:
    """A form that is sent twice gives the role once."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "panellist"},
        )
        first = client.post(
            "/tournaments/iv/debates/1/judges/3/role",
            data={"role": "chair"},
        )
        second = client.post(
            "/tournaments/iv/debates/1/judges/3/role",
            data={"role": "chair"},
        )

    assert "Ivana Horvat: chair" in first.text
    assert "Ivana Horvat: chair" in second.text


def test_role_above_the_highest_that_a_judge_should_have_is_marked() -> None:
    """The judge is given the role all the same, as nobody better may be free."""
    with http_client() as client:
        _draw_round(client)
        page = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "chair"},
        )

    assert "Mary Somerville: chair (above their highest role, panellist)" in page.text


def test_chair_is_offered_only_while_a_debate_has_none() -> None:
    """A second chair is not a role that a judge can be added with, or be given."""
    with http_client() as client:
        _draw_round(client)
        without_chair = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        with_chair = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )

    option = '<option value="chair">Chair</option>'
    button = "Make Mary Somerville chair</button>"
    assert option in without_chair.text
    assert button in without_chair.text
    assert "Ivana Horvat: chair" in with_chair.text
    assert option not in with_chair.text
    assert button not in with_chair.text


def test_judge_is_taken_off_their_debate() -> None:
    """They can then be put on another, or left without one."""
    with http_client() as client:
        _draw_round(client)
        on_debate = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        taken_off = client.post("/tournaments/iv/debates/1/judges/3/delete")

    assert "Ivana Horvat: chair" in on_debate.text
    assert "Ivana Horvat: chair" not in taken_off.text
    assert "<li>Ivana Horvat (chair, 8)</li>" in taken_off.text


def test_page_lists_what_the_panels_still_need() -> None:
    """A debate without a chair, and a judge who can no longer come, stand out."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        ).raise_for_status()
        page = client.get("/tournaments/iv/rounds/1/draw/judges")
        round_page = client.get("/tournaments/iv/rounds/1")

    assert "Debates without a chair" in page.text
    assert "Mary Somerville, panellist in Room 3.204" in page.text
    assert "1 debate is without a chair" in round_page.text
    assert "1 judge on a debate is not available" in round_page.text


def test_held_debate_asks_for_nothing_more() -> None:
    """It is over, so no chair, judge, acceptance, or announcement is asked for."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        ).raise_for_status()
        client.post(
            "/tournaments/iv/judges/2/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 1},
        ).raise_for_status()
        _save_result(client, debate_id=1)
        page = client.get("/tournaments/iv/rounds/1/draw/judges")
        round_page = client.get("/tournaments/iv/rounds/1")
        draw_page = client.get("/tournaments/iv/rounds/1/draw")

    assert "Mary Somerville: panellist" in page.text
    assert "Debates without a chair" not in page.text
    assert "Mary Somerville, panellist in Room 3.204" not in page.text
    assert "Conflicts that have not been accepted" not in page.text
    assert "on a debate is not available" not in round_page.text
    assert "a conflict that has not been accepted" not in round_page.text
    assert "It has not been announced" not in round_page.text
    assert "Mark this draw as announced" not in draw_page.text


def test_judge_who_is_not_available_is_offered_only_to_a_held_debate() -> None:
    """A debate that has a result can still be given a judge who stood in."""
    with http_client() as client:
        _draw_round(client)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        ).raise_for_status()
        before_the_result = client.get("/tournaments/iv/rounds/1/draw/judges")
        _save_result(client, debate_id=1)
        after_the_result = client.get("/tournaments/iv/rounds/1/draw/judges")

    option = '<option value="2">Mary Somerville (panellist, 8)</option>'
    assert option not in before_the_result.text
    assert option in after_the_result.text


def test_conflict_recorded_later_is_accepted_from_the_page() -> None:
    """Until then it is listed apart with a button, and the round's page flags it."""
    coach = (
        '{"type":"with_speaker","speaker_id":1,"level":"never",'
        '"reason":{"type":"judge_speaker_conflict","kind_id":1}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        client.post(
            "/tournaments/iv/judges/3/speaker-conflicts",
            data={"speaker_id": 1, "kind_id": 1},
        )
        before = client.get("/tournaments/iv/rounds/1/draw/judges")
        round_before = client.get("/tournaments/iv/rounds/1")
        after = client.post(
            "/tournaments/iv/debates/1/judges/3/accepted-conflicts",
            data={"accepting": [coach]},
        )
        round_after = client.get("/tournaments/iv/rounds/1")

    conflict = "Ivana Horvat and Alan Turing (Manchester A): Coach (never)"
    assert f"Room 3.204: {conflict}" in before.text
    assert coach in html.unescape(before.text)
    assert "1 debate has a conflict that has not been accepted" in round_before.text
    assert "Conflicts that have not been accepted" not in after.text
    assert f"Accepted: {conflict}" in after.text
    assert "a conflict that has not been accepted" not in round_after.text


def test_conflict_between_seated_judges_is_listed_once_until_it_is_accepted() -> None:
    """Each of the two has it with the other, and accepting it once is for both."""
    partner = (
        '{"type":"with_judge","other_judge_id":3,"level":"never",'
        '"reason":{"type":"judge_judge_conflict","kind_id":2}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        client.post(
            "/tournaments/iv/judges/3/judge-conflicts",
            data={"other_judge_id": 2, "kind_id": 2},
        )
        before = client.get("/tournaments/iv/rounds/1/draw/judges")
        after = client.post(
            "/tournaments/iv/debates/1/judges/2/accepted-conflicts",
            data={"accepting": [partner]},
        )

    conflict = "Mary Somerville and Ivana Horvat: Partner (never)"
    assert f"Room 3.204: {conflict}" in before.text
    assert before.text.count("Partner (never)") == 1
    assert partner in html.unescape(before.text)
    assert "Conflicts that have not been accepted" not in after.text
    assert f"Accepted: {conflict}" in after.text
    assert "Accepted: Ivana Horvat and Mary Somerville: Partner (never)" in after.text


@pytest.mark.parametrize(
    ("judge_id", "status"),
    [
        pytest.param(
            3,
            http.HTTPStatus.CONFLICT,
            id="judge does not have the conflict",
        ),
        pytest.param(2, http.HTTPStatus.NOT_FOUND, id="judge is not on the debate"),
    ],
)
def test_old_page_cannot_accept_a_conflict(
    judge_id: int,
    status: http.HTTPStatus,
) -> None:
    """A conflict is only accepted for a judge who has it, in a seat that they have."""
    coach = (
        '{"type":"with_speaker","speaker_id":1,"level":"never",'
        '"reason":{"type":"judge_speaker_conflict","kind_id":1}}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        response = client.post(
            f"/tournaments/iv/debates/1/judges/{judge_id}/accepted-conflicts",
            data={"accepting": [coach]},
        )

    assert response.status_code == status


def test_old_page_cannot_add_a_judge_who_is_on_a_debate() -> None:
    """A judge who has been put on a debate is not put on it again as something else."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        response = client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "panellist"},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat: chair" in page.text


def test_old_page_cannot_give_a_debate_a_second_chair() -> None:
    """A chair who was put there after the page was opened does not lose the chair."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        response = client.post(
            "/tournaments/iv/debates/1/judges/2/role",
            data={"role": "chair"},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat: chair" in page.text
    assert "Mary Somerville: panellist" in page.text


def test_old_page_cannot_move_a_judge_who_has_left_the_debate() -> None:
    """A judge who has gone to another debate is not taken off that one instead."""
    with http_client() as client:
        _draw_two_debates(client)
        client.post(
            "/tournaments/iv/debates/2/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        response = client.post("/tournaments/iv/debates/1/judges/3/delete")
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert page.text.count("Ivana Horvat: chair") == 1


def test_draw_is_cleared_of_judges_before_it_is_deleted() -> None:
    """The round's page offers to take every judge off, in place of deleting."""
    seat = '{"judge_id":3,"debate_id":1,"role":"chair"}'
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        with_judges = client.get("/tournaments/iv/rounds/1")
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debates": '{"debate_id": 1, "revision": 0}'},
        )
        cleared = client.post(
            "/tournaments/iv/rounds/1/draw/judges/delete",
            data={"seats": [seat]},
        )

    assert seat in html.unescape(with_judges.text)
    assert "<button>Delete this draw</button>" not in with_judges.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "<button>Delete this draw</button>" in cleared.text


@pytest.mark.parametrize(
    "shown",
    [
        pytest.param(
            ['{"judge_id":3,"debate_id":1,"role":"chair"}'],
            id="a judge has been added since",
        ),
        pytest.param(
            [
                '{"judge_id":3,"debate_id":1,"role":"panellist"}',
                '{"judge_id":2,"debate_id":1,"role":"panellist"}',
            ],
            id="a judge has changed role since",
        ),
    ],
)
def test_old_page_cannot_take_every_judge_off(shown: list[str]) -> None:
    """Judges are not taken off unless they all sit where the page showed them."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "panellist"},
        )
        response = client.post(
            "/tournaments/iv/rounds/1/draw/judges/delete",
            data={"seats": shown},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat: chair" in page.text


def test_every_judge_stays_once_a_debate_has_been_held() -> None:
    """Its panel records who judged, so a page from before the result clears nothing."""
    seat = '{"judge_id":3,"debate_id":1,"role":"chair"}'
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        _save_result(client, debate_id=1)
        response = client.post(
            "/tournaments/iv/rounds/1/draw/judges/delete",
            data={"seats": [seat]},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat: chair" in page.text


def test_judge_on_a_debate_is_not_deleted() -> None:
    """Their page says which rounds they are judging in, in place of deleting."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        page = client.get("/tournaments/iv/judges/3")
        refused = client.post("/tournaments/iv/judges/3/delete")

    assert "Ivana Horvat is on a debate in each of these rounds" in page.text
    assert "Round 1" in page.text
    assert "Delete Ivana Horvat" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT


def test_printed_draw_lists_the_judges_of_each_debate() -> None:
    """They are listed from the chair down in its row, and by name in a second table."""
    with http_client() as client:
        _draw_two_debates(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "panellist"},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "chair"},
        )
        client.post(
            "/tournaments/iv/debates/2/judges",
            data={"judge_id": 1, "role": "chair"},
        )
        page = client.get("/tournaments/iv/rounds/1/draw")

    by_room, by_judge = page.text.split("By judge")
    assert "<td>Mary Somerville (chair), Ivana Horvat (panellist)</td>" in by_room
    assert "<td>Emmeline Pankhurst (chair)</td>" in by_room
    assert by_judge.index("Ivana Horvat") < by_judge.index("Mary Somerville")


def test_proposed_judges_are_put_on_their_debate_from_the_page() -> None:
    """The page moves nobody, and its form sends back the moves that it proposed."""
    chair = (
        '{"judge_id":3,"origin":{"type":"unplaced"},"destination":'
        '{"type":"seat","debate_id":1,"role":"chair"},"accepting":[]}'
    )
    panellist = (
        '{"judge_id":2,"origin":{"type":"unplaced"},"destination":'
        '{"type":"seat","debate_id":1,"role":"panellist"},"accepting":[]}'
    )
    with http_client() as client:
        _draw_round(client)
        panels = client.get("/tournaments/iv/rounds/1/draw/judges")
        proposed = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")
        waiting = client.get("/tournaments/iv/rounds/1/draw/judges")
        moved = client.post(
            "/tournaments/iv/rounds/1/draw/judges/proposal",
            data={"moves": [panellist, chair]},
        )

    on_debate, left_out = proposed.text.split("left without a debate")
    assert "/tournaments/iv/rounds/1/draw/judges/proposal" in panels.text
    assert "Ivana Horvat: chair, proposed (score 8)" in on_debate
    assert "Mary Somerville: panellist, proposed (score 8)" in on_debate
    assert "Emmeline Pankhurst (chair, 8)" in left_out
    assert chair in html.unescape(proposed.text)
    assert panellist in html.unescape(proposed.text)
    assert "No judges yet." in waiting.text
    assert "Ivana Horvat: chair" in moved.text
    assert "Mary Somerville: panellist" in moved.text


def test_pages_show_each_judge_with_their_score_in_the_round() -> None:
    """Ivana Horvat's score changes after round 1, so round 2 shows the new one."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/judges/3/score-changes",
            data={"round_id": 1, "score": 4},
        )
        first = client.get("/tournaments/iv/rounds/1/draw/judges")
        _save_result(client, debate_id=1)
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        client.post("/tournaments/iv/rounds/2/draw")
        second = client.get("/tournaments/iv/rounds/2/draw/judges")
        proposed = client.get("/tournaments/iv/rounds/2/draw/judges/proposal")

    assert "<li>Ivana Horvat (chair, 8)</li>" in first.text
    assert "<li>Ivana Horvat (chair, 4)</li>" in second.text
    assert "Ivana Horvat: chair, proposed (score 4)" in proposed.text


def test_conflict_that_a_proposed_judge_would_accept_is_accepted_from_the_page() -> (
    None
):
    """The page says it in words, and its form sends the move that accepts it."""
    chair = (
        '{"judge_id":3,"origin":{"type":"unplaced"},"destination":'
        '{"type":"seat","debate_id":1,"role":"chair"},"accepting":[]}'
    )
    panellist = (
        '{"judge_id":2,"origin":{"type":"unplaced"},"destination":'
        '{"type":"seat","debate_id":1,"role":"panellist"},"accepting":'
        '[{"type":"with_speaker","speaker_id":3,"level":"avoid",'
        '"reason":{"type":"judge_speaker_conflict","kind_id":3}}]}'
    )
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Former teammate", "level": "avoid"},
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 3,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 2,
                    "speaker_id": 3,
                },
            },
        ).raise_for_status()
        proposed = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")
        moved = client.post(
            "/tournaments/iv/rounds/1/draw/judges/proposal",
            data={"moves": [panellist, chair]},
        )

    conflict = "Mary Somerville and Ada Lovelace (Imperial A): Former teammate (avoid)"
    assert f"Would accept: {conflict}" in proposed.text
    assert panellist in html.unescape(proposed.text)
    assert f"Accepted: {conflict}" in moved.text


def test_proposal_page_lists_each_debate_with_its_own_judges() -> None:
    """A stronger judge who is passed over is named under the debate that they miss."""
    with http_client() as client:
        _draw_two_debates(client)
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={
                "moves": [
                    {"debate_id": 1, "room_id": 1},
                    {"debate_id": 2, "room_id": 2},
                ],
            },
        ).raise_for_status()
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 10,
            },
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Partner", "level": "never"},
        )
        client.post(
            "/tournaments/iv/judges/4/judge-conflicts",
            data={"other_judge_id": 3, "kind_id": 1},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "panellist"},
        )
        client.post(
            "/tournaments/iv/debates/2/judges",
            data={"judge_id": 2, "role": "chair"},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")

    top, bottom = page.text.split("Room 4.209")
    assert "One of 2 debates that are as important as each other." in top
    assert "Ivana Horvat: panellist, on the debate already (score 8)" in top
    assert "Emmeline Pankhurst: chair, proposed (score 8)" in top
    assert "Passed over as chair:" in top
    assert "On this debate: Mary Somerville and Ivana Horvat: Partner (never)" in top
    assert "Mary Somerville: panellist, proposed" not in top
    assert "Mary Somerville: chair, on the debate already (score 8)" in bottom
    assert "Mary Somerville: panellist, proposed (score 10)" in bottom
    assert "Passed over as chair:" not in bottom
    assert "No chair." not in page.text


def test_proposal_page_names_the_room_that_a_stronger_chair_is_proposed_for() -> None:
    """The weaker chair of the more important debate can never chair that room."""
    with http_client() as client:
        _draw_two_debates(client)
        _save_result(client, debate_id=1)
        _save_result(client, debate_id=2)
        last = client.get("/api/v1/debates/1").json()["team_ids"]["closing_opposition"]
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/tournaments/iv/rounds/2/draw").raise_for_status()
        debates = client.get(
            "/api/v1/debates", params={"tournament_id": 1, "round_id": 2}
        ).json()
        [top] = [
            debate["id"]
            for debate in debates
            if last not in debate["team_ids"].values()
        ]
        [bottom] = [
            debate["id"] for debate in debates if last in debate["team_ids"].values()
        ]
        client.patch(
            "/api/v1/rounds/2/draw/rooms",
            json={
                "moves": [
                    {"debate_id": top, "room_id": 1},
                    {"debate_id": bottom, "room_id": 2},
                ],
            },
        ).raise_for_status()
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": "Mary Somerville",
                "institution_id": "none",
                "highest_role": "chair",
                "base_score": 10,
            },
        )
        client.post(
            "/tournaments/iv/conflicts/kinds",
            data={"name": "Partner", "level": "never"},
        )
        client.post(
            "/api/v1/recorded-conflicts",
            json={
                "kind_id": 1,
                "between": {
                    "type": "judge_and_speaker",
                    "judge_id": 1,
                    "speaker_id": last * 2,
                },
            },
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        )
        client.patch(
            "/api/v1/rounds/2/availability",
            json={"judges": [{"judge_id": 3, "is_available": False}]},
        )
        page = client.get("/tournaments/iv/rounds/2/draw/judges/proposal")

    assert "Emmeline Pankhurst: chair, proposed (score 8)" in page.text
    assert "Mary Somerville: chair, proposed (score 10)" in page.text
    assert (
        "If the two chairs swapped, in Room 4.209: "
        "Emmeline Pankhurst and Rosalind Franklin"
    ) in page.text


def test_proposal_page_says_how_often_a_judge_has_judged_each_team() -> None:
    """A judge is still proposed for teams they have judged if nobody else can chair."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        _save_result(client, debate_id=1)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/tournaments/iv/rounds/2/draw").raise_for_status()
        client.post(
            "/tournaments/iv/debates/2/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        _save_result(client, debate_id=2)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 3", "sequence": 3, "tournament_id": 1},
        )
        client.post("/tournaments/iv/rounds/3/draw").raise_for_status()
        page = client.get("/tournaments/iv/rounds/3/draw/judges/proposal")

    assert "Ivana Horvat: chair, proposed (score 8)" in page.text
    assert (
        "Has judged before: "
        "Manchester A (2), Imperial A (2), Oxford A (2), Zagreb A (2)"
    ) in page.text


def test_proposal_page_says_why_a_debate_would_have_no_chair() -> None:
    """One who could chair is not available, and a conflict rules the other out."""
    with http_client() as client:
        _draw_round(client)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 3, "is_available": False}]},
        ).raise_for_status()
        page = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")

    assert "No chair." in page.text
    assert "Ivana Horvat" not in page.text
    assert "Passed over as chair:" in page.text
    assert (
        "On this debate: Emmeline Pankhurst and Alan Turing (Manchester A): "
        "both from Manchester (never)"
    ) in page.text


def test_proposal_that_has_changed_since_the_page_showed_it_is_not_made() -> None:
    """A debate that has been held since gets nobody, as its panel says who judged."""
    chair = (
        '{"judge_id":3,"origin":{"type":"unplaced"},"destination":'
        '{"type":"seat","debate_id":1,"role":"chair"},"accepting":[]}'
    )
    with http_client() as client:
        _draw_round(client)
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 2, "is_available": False}]},
        )
        proposed = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")
        _save_result(client, debate_id=1)
        response = client.post(
            "/tournaments/iv/rounds/1/draw/judges/proposal",
            data={"moves": [chair]},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert chair in html.unescape(proposed.text)
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ivana Horvat: chair" not in page.text


def test_proposal_page_counts_a_chair_who_is_on_the_debate_already() -> None:
    """The debate is not said to lack a chair, and the free judge is a panellist."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")

    assert "Ivana Horvat: chair, on the debate already" in page.text
    assert "Mary Somerville: panellist, proposed (score 8)" in page.text
    assert "No chair." not in page.text


def test_proposal_page_marks_a_seated_judge_who_is_not_available() -> None:
    """A chair who can no longer come still counts as the chair, so the page says so."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"judges": [{"judge_id": 3, "is_available": False}]},
        ).raise_for_status()
        page = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")

    assert "Ivana Horvat: chair, on the debate already, not available" in page.text


def test_proposal_is_not_offered_once_every_debate_has_been_held() -> None:
    """A judge who is free cannot be put on a debate that has a result."""
    with http_client() as client:
        _draw_round(client)
        _save_result(client, debate_id=1)
        page = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert "Ivana Horvat (chair, 8)" in page.text
    assert "/tournaments/iv/rounds/1/draw/judges/proposal" not in page.text


def test_round_without_a_draw_has_no_proposal_page() -> None:
    """There are no debates to propose judges for until the round is drawn."""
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
        response = client.get("/tournaments/iv/rounds/1/draw/judges/proposal")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_round_without_a_draw_has_no_panels_page() -> None:
    """There are no debates to put judges on until the round is drawn."""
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
        round_page = client.get("/tournaments/iv/rounds/1")
        response = client.get("/tournaments/iv/rounds/1/draw/judges")

    assert round_page.status_code == http.HTTPStatus.OK
    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_round_lists_judges_who_moved_since_the_announcement() -> None:
    """Each is listed with the seat and room that people were told, and the new ones."""
    with http_client() as client:
        _draw_round(client)
        client.post("/tournaments/iv/rooms", data={"names": "Room 4.209"})
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        shown = client.get("/tournaments/iv/rounds/1/draw")
        debate = client.get("/api/v1/debates/1").json()
        announced = {
            "debate_id": 1,
            "room_name": "Room 3.204",
            "team_ids": debate["team_ids"],
            "judges": [{"judge_id": 3, "role": "chair"}],
        }
        first = json.dumps({"debates": [announced]}, separators=(",", ":"))
        client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": first},
        ).raise_for_status()
        client.post(
            "/tournaments/iv/rounds/1/draw/rooms",
            data={"room_ids": '{"1": 2}'},
        )
        client.post(
            "/tournaments/iv/debates/1/judges/3/role",
            data={"role": "panellist"},
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 2, "role": "chair"},
        )
        page = client.get("/tournaments/iv/rounds/1")

    _, to_announce = page.text.split("Changes to announce")
    moved_debates, moved_judges = to_announce.split('<th scope="col">Judge</th>')
    assert first in html.unescape(shown.text)
    assert (
        moved_debates.index("Judge: Ivana Horvat")
        < moved_debates.index("Room 4.209")
        < moved_debates.index("Judge: Mary Somerville")
    )
    assert (
        moved_judges.index("Ivana Horvat")
        < moved_judges.index("Chair in Room 3.204")
        < moved_judges.index("Panellist in Room 4.209")
        < moved_judges.index("Mary Somerville")
        < moved_judges.index("Not on a debate")
        < moved_judges.index("Chair in Room 4.209")
    )


def test_draw_that_changed_while_on_show_is_not_marked_as_announced() -> None:
    """Those who saw it are owed the changes, which are listed with the draw to mark."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": 3, "role": "chair"},
        )
        debate = client.get("/api/v1/debates/1").json()
        shown = {
            "debate_id": 1,
            "room_name": "Room 3.204",
            "team_ids": debate["team_ids"],
            "judges": [],
        }
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/announcement",
            data={"draw": json.dumps({"debates": [shown]})},
        )
        page = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert (
        refused.text.index("Ivana Horvat")
        < refused.text.index("Not on a debate")
        < refused.text.index("Chair in Room 3.204")
    )
    assert '"judges":[{"judge_id":3,"role":"chair"}]' in html.unescape(refused.text)
    assert "It has not been announced" in page.text
