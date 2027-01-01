import http
from collections.abc import Mapping
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_round(client: TestClient) -> None:
    """Draw a round whose only debate has judge 1, Dorothy Hodgkin, as its chair.

    Team 1 is Manchester, with speakers 1 to 3 and 7, and team 2 is Zagreb, with 4 to 6.
    """
    client.post(
        "/",
        data={
            "name": "Manchester Schools",
            "slug": "schools",
            "format": "wsdc",
            "rounds": 1,
        },
    )
    for team in ("Manchester", "Zagreb"):
        client.post(
            "/tournaments/schools/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Ada Lovelace", "Mary Somerville"],
                "institution_ids": ["none", "none", "none"],
            },
        )
    client.post(
        "/tournaments/schools/teams/1/speakers",
        data={"name": "Emmeline Pankhurst", "institution_id": "none"},
    ).raise_for_status()
    client.post("/tournaments/schools/rooms", data={"names": "Room 3.204"})
    client.post("/tournaments/schools/preliminary-draw").raise_for_status()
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


def _add_panellist(client: TestClient, judge_id: int, name: str) -> None:
    """Add a judge, who gets this ID, and put them on the debate too."""
    client.post(
        "/tournaments/schools/judges",
        data={
            "name": name,
            "institution_id": "none",
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/tournaments/schools/debates/1/judges",
        data={"judge_id": judge_id, "role": "panellist"},
    ).raise_for_status()


def _mark_team(judge_id: int, team_id: int, *, style: int) -> dict[str, object]:
    """Give each main speech of a team this style, and its reply half as much."""
    marks = f"ballots.{judge_id}.marks.{team_id}"
    return {
        f"{marks}.first.style": style,
        f"{marks}.first.content": 28,
        f"{marks}.first.strategy": 14,
        f"{marks}.first.points_of_information": "",
        f"{marks}.second.style": style,
        f"{marks}.second.content": 28,
        f"{marks}.second.strategy": 14,
        f"{marks}.second.points_of_information": "",
        f"{marks}.third.style": style,
        f"{marks}.third.content": 28,
        f"{marks}.third.strategy": 14,
        f"{marks}.third.points_of_information": "",
        f"{marks}.reply.style": style / 2,
        f"{marks}.reply.content": 14,
        f"{marks}.reply.strategy": 7,
    }


def _fill_in_ballots(
    client: TestClient,
    *,
    judge_ids: Sequence[int] = (1,),
) -> dict[str, object]:
    """Fill in the page, with a ballot for Manchester from each of these judges."""
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    form: dict[str, object] = {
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
    }
    for judge_id in judge_ids:
        form[f"ballots.{judge_id}.vote"] = 1
        form |= _mark_team(judge_id, 1, style=30) | _mark_team(judge_id, 2, style=28)
    return form


def _save_result(client: TestClient, form: Mapping[str, object]) -> httpx2.Response:
    return client.post("/tournaments/schools/debates/1/wsdc-result", data=form)


def test_blank_page_has_nothing_to_put_right() -> None:
    with http_client() as client:
        _draw_round(client)
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert "The decision will appear here." in page.text
    assert 'role="alert"' not in page.text
    assert "aria-invalid" not in page.text


def test_saved_result_is_shown_with_the_round() -> None:
    """The panel is short of two judges, who count for the winner."""
    with http_client() as client:
        _draw_round(client)
        response = _save_result(client, _fill_in_ballots(client))

    assert "Manchester: won 3-0 (1-0 cast), 252 points" in response.text
    assert "Zagreb: lost 0-3 (0-1 cast), 245 points" in response.text


def test_saved_result_opens_for_correction() -> None:
    """The page has the marks, and who spoke in the place of whom."""
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client) | {
            "ballots.1.marks.1.first.style": "30,5",
            "speakers.1.gave.third": 1,
            "speakers.1.in_place_of.third": 3,
        }
        _save_result(client, form).raise_for_status()
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert 'value="30.5"' in page.text
    assert "<details open>" in page.text
    assert '<option value="3" selected>Mary Somerville</option>' in page.text
    assert "Manchester has 1 substitute speech" in page.text


def test_page_points_at_each_mark_to_put_right() -> None:
    """It keeps what was typed, so that it can be checked against the paper ballot."""
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client) | {
            "ballots.1.marks.1.second.content": "3O",
            "ballots.1.marks.1.second.strategy": "",
            "ballots.1.marks.2.reply.style": "31",
        }
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert (
        "Dorothy Hodgkin, Manchester, second speech: content is &#34;3O&#34;, not from "
        "24 to 32, in whole or half marks, strategy is missing."
    ) in response.text
    assert (
        "Dorothy Hodgkin, Zagreb, reply: style is &#34;31&#34;, not from 12 to 16, in "
        "whole or half marks."
    ) in response.text
    assert 'value="3O"' in response.text
    assert response.text.count('aria-invalid="true"') == 3


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        pytest.param(
            _mark_team(1, 2, style=30),
            "Dorothy Hodgkin gives both teams the same total.",
            id="tied ballot",
        ),
        pytest.param(
            {"ballots.1.vote": 2},
            "Dorothy Hodgkin votes for Zagreb, but gives Manchester more marks.",
            id="vote for the team with fewer marks",
        ),
        pytest.param(
            {"ballots.1.vote": ""},
            "The ballot of Dorothy Hodgkin needs a winner.",
            id="ballot without a winner",
        ),
        pytest.param(
            {
                "ballots.1.marks.1.first.style": 32,
                "ballots.1.marks.1.first.content": 32,
                "ballots.1.marks.1.first.strategy": 16,
                "ballots.1.marks.1.first.points_of_information": 1,
            },
            "Dorothy Hodgkin, Manchester, first speech: adds up to 81, not from 60 to 80, in whole or half marks.",
            id="speech over 80",
        ),
        pytest.param(
            {"speakers.1.gave.reply": 99},
            "Manchester has no speaker for: reply.",
            id="speaker who has been deleted",
        ),
        pytest.param(
            {"speakers.1.gave.second": 1},
            "Manchester has the same speaker for two main speeches.",
            id="same speaker twice",
        ),
        pytest.param(
            {"speakers.1.gave.reply": 7},
            "reply from one of its three speakers in this debate.",
            id="reply by the fourth speaker",
        ),
        pytest.param(
            {"ballots.1.is_absent": "true"},
            "Dorothy Hodgkin is ticked as absent, but has a ballot.",
            id="absent judge with marks",
        ),
        pytest.param(
            {"senior_judge_id": 2},
            "The senior judge has to be one who gave a ballot.",
            id="senior judge without a ballot",
        ),
    ],
)
def test_page_says_what_is_wrong_with_a_result(
    change: dict[str, object],
    refusal: str,
) -> None:
    with http_client() as client:
        _draw_round(client)
        response = _save_result(client, _fill_in_ballots(client) | change)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert refusal in response.text


def test_page_names_a_team_with_too_few_speakers() -> None:
    with http_client() as client:
        _draw_round(client)
        client.post("/tournaments/schools/teams/2/speakers/6/delete").raise_for_status()
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert "Zagreb needs three speakers before you can save ballots." in page.text
    assert "Manchester needs three speakers" not in page.text


def test_senior_judge_decides_when_the_ballots_are_evenly_split() -> None:
    """The page asks for one, instead of choosing the chair."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        split = (
            _fill_in_ballots(client, judge_ids=[1, 2])
            | _mark_team(2, 2, style=32)
            | {"ballots.2.vote": 2}
        )
        refused = _save_result(client, split)
        saved = _save_result(client, split | {"senior_judge_id": 2})
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert refused.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "The ballots are evenly split" in refused.text
    assert "Zagreb: won 2-1 (1-1 cast)" in saved.text
    assert '<option value="2" selected>Rosalind Franklin</option>' in page.text


def test_field_that_the_page_does_not_have_is_refused() -> None:
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client) | {"ballots.1.marks.1.fourth.style": 30}
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


def test_totals_can_be_checked_before_saving() -> None:
    """They come from the fields as they are, and nothing is saved."""
    with http_client() as client:
        _draw_round(client)
        totals = client.query(
            "/tournaments/schools/debates/1/wsdc-result/totals",
            data=_fill_in_ballots(client),
        )
        result = client.get("/api/v1/debates/1/result")

    assert '<hx-partial hx-target="#totals-1">' in totals.text
    assert "Votes for: Manchester" in totals.text
    assert "Manchester: won 3-0 (1-0 cast), 252 points" in totals.text
    assert result.status_code == http.HTTPStatus.NOT_FOUND


def test_team_has_a_total_once_its_marks_are_in() -> None:
    """There is no decision until the ballot is finished."""
    with http_client() as client:
        _draw_round(client)
        totals = client.query(
            "/tournaments/schools/debates/1/wsdc-result/totals",
            data=_fill_in_ballots(client) | {"ballots.1.marks.2.first.style": ""},
        )

    assert "<td>252</td>" in totals.text
    assert "The decision will appear here." in totals.text
    assert "style is missing" not in totals.text


@pytest.mark.parametrize(
    ("marks", "reason"),
    [
        pytest.param(
            _mark_team(2, 2, style=32) | {"ballots.2.vote": 2},
            "The ballots are evenly split",
            id="even split",
        ),
        pytest.param(
            {"ballots.1.marks.1.first.style": 45},
            "Dorothy Hodgkin, Manchester, first speech:",
            id="mark that is too high",
        ),
    ],
)
def test_totals_say_why_ballots_with_every_mark_decide_nothing(
    marks: dict[str, object],
    reason: str,
) -> None:
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        totals = client.query(
            "/tournaments/schools/debates/1/wsdc-result/totals",
            data=_fill_in_ballots(client, judge_ids=[1, 2]) | marks,
        )

    assert reason in totals.text


@pytest.mark.parametrize(
    ("ballot", "refusal"),
    [
        pytest.param(
            {"ballots.1.is_absent": "false"},
            "The ballot of Dorothy Hodgkin is blank.",
            id="blank",
        ),
        pytest.param(
            {"ballots.1.is_absent": "true"},
            "At least one judge has to give a ballot.",
            id="only judge was absent",
        ),
    ],
)
def test_result_needs_a_ballot(ballot: dict[str, object], refusal: str) -> None:
    with http_client() as client:
        _draw_round(client)
        response = _save_result(client, _fill_in_ballots(client, judge_ids=[]) | ballot)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert refusal in response.text


def test_absent_judge_does_not_need_marks() -> None:
    """The page remembers that they gave no ballot."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        form = _fill_in_ballots(client) | {"ballots.2.is_absent": "true"}
        saved = _save_result(client, form)
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert "won 3-0 (1-0 cast)" in saved.text
    assert 'name="ballots.2.is_absent" value="true" checked' in page.text


def test_result_saved_elsewhere_is_shown_beside_the_one_typed() -> None:
    """Each judge's ballot is compared, and saving again replaces the other result."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        _save_result(client, _fill_in_ballots(client, judge_ids=[1, 2]))
        typed = (
            _fill_in_ballots(client)
            | _mark_team(1, 2, style=32)
            | {"ballots.1.vote": 2, "ballots.2.is_absent": "true"}
        )
        refused = _save_result(client, typed)
        replaced = _save_result(client, typed | {"revision": 1})

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "votes for Manchester</td>" in refused.text
    assert "votes for Zagreb</td>" in refused.text
    assert "<td>absent</td>" in refused.text
    assert "Alan Turing, Ada Lovelace, Mary Somerville, reply by Alan Turing" in (
        refused.text
    )
    assert "Dorothy Hodgkin, Zagreb, first speech</th>" in refused.text
    assert "<td>style 28, content 28, strategy 14, points of information 0</td>" in (
        refused.text
    )
    assert "<td>style 32, content 28, strategy 14, points of information 0</td>" in (
        refused.text
    )
    assert "Replace the saved result</button>" in refused.text
    assert 'name="revision" value="1"' in refused.text
    assert "Zagreb: won 3-0 (1-0 cast), 259 points" in replaced.text


def test_comparison_shows_a_difference_in_only_the_senior_judge() -> None:
    """The ballots agree, so the casting vote does not change who won."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        form = _fill_in_ballots(client, judge_ids=[1, 2])
        _save_result(client, form | {"senior_judge_id": 2})
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.text.count("<strong>Different</strong>") == 1
    assert "Senior judge</th>" in response.text
    assert "<td>Rosalind Franklin</td>" in response.text


def test_unfinished_ballots_are_compared_with_a_result_saved_elsewhere() -> None:
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client)
        _save_result(client, form)
        unfinished = {"ballots.1.marks.1.first.style": "", "speakers.1.gave.reply": ""}
        response = _save_result(client, form | unfinished)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "<td>no result yet</td>" in response.text
    assert "<td>not all chosen</td>" in response.text
    assert "Manchester not finished" in response.text
    assert "Replace the saved result" not in response.text


def test_page_says_that_the_result_was_deleted_since_it_opened() -> None:
    """There is nothing to compare, and the ballots are kept."""
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client)
        _save_result(client, form)
        client.post(
            "/tournaments/schools/debates/1/result/delete",
            data={"revision": 1},
        ).raise_for_status()
        response = _save_result(client, form | {"revision": 1})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "it has no saved result" in response.text
    assert "Replace the saved result" not in response.text
    assert 'value="30"' in response.text


def test_page_names_the_judges_who_changed_since_it_opened() -> None:
    """The ballot that is left out is shown, and the others stay with their judges."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        _add_panellist(client, 3, "Kathleen Ollerenshaw")
        form = (
            _fill_in_ballots(client)
            | _mark_team(2, 1, style=28)
            | _mark_team(2, 2, style=30)
            | {"ballots.2.vote": 2}
            | {"ballots.3.marks.1.first.style": ""}
        )
        client.post("/tournaments/schools/debates/1/judges/2/delete").raise_for_status()
        client.post("/tournaments/schools/debates/1/judges/3/delete").raise_for_status()
        _add_panellist(client, 4, "Emmy Noether")
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    alert = response.text.split('<div role="alert">')[1].split("</div>")[0]
    assert "Rosalind Franklin no longer has a vote in this debate, so their" in alert
    assert "Zagreb 252" in alert
    assert "Manchester 245" in alert
    assert "votes for Zagreb." in alert
    assert "Kathleen Ollerenshaw no longer has a vote in this debate." in alert
    assert "Emmy Noether was given a vote after you opened the page." in alert
    assert "Votes for: Manchester" in response.text


def test_ballot_is_not_left_out_unseen_when_the_rest_is_saved_already() -> None:
    """Another page saved the same ballots after Rosalind Franklin left the panel."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        form = _fill_in_ballots(client, judge_ids=[1, 2])
        client.post("/tournaments/schools/debates/1/judges/2/delete").raise_for_status()
        _save_result(client, _fill_in_ballots(client)).raise_for_status()
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "so their ballot is left out" in response.text


def test_ballots_stay_on_the_page_when_a_team_has_withdrawn_meanwhile() -> None:
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client)
        client.post(
            "/tournaments/schools/teams/2/withdrawal",
            data={"round_id": 1},
        ).raise_for_status()
        response = _save_result(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Zagreb has withdrawn, so this debate is not held." in response.text
    assert '/tournaments/schools/teams/2" target="_blank">Put Zagreb back</a>' in (
        response.text
    )
    assert "Votes for: Manchester" in response.text


def test_only_trainees_can_join_a_debate_that_ballots_have_decided() -> None:
    """A trainee stays one, and the page offers no other role."""
    with http_client() as client:
        _draw_round(client)
        _save_result(client, _fill_in_ballots(client))
        for name in ("Rosalind Franklin", "Emmy Noether"):
            client.post(
                "/tournaments/schools/judges",
                data={
                    "name": name,
                    "institution_id": "none",
                    "highest_role": "chair",
                    "base_score": 8,
                },
            )
        page = client.post(
            "/tournaments/schools/debates/1/judges",
            data={"judge_id": 2, "role": "trainee"},
        )
        refused = client.post(
            "/tournaments/schools/debates/1/judges",
            data={"judge_id": 3, "role": "panellist"},
        )

    assert '<option value="trainee">Trainee</option>' in page.text
    assert '<option value="panellist">Panellist</option>' not in page.text
    assert "Make Rosalind Franklin" not in page.text
    assert "cannot have a vote" in refused.text


def test_absent_judge_is_offered_their_vote_back() -> None:
    """They can have it as a trainee on the debate, and once they are off it."""
    judge = "/tournaments/schools/debates/1/judges/2"
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        form = _fill_in_ballots(client) | {"ballots.2.is_absent": "true"}
        _save_result(client, form)
        as_trainee = client.post(f"{judge}/role", data={"role": "trainee"})
        off_debate = client.post(f"{judge}/delete")

    assert "Make Rosalind Franklin panellist</button>" in as_trainee.text
    assert '<option value="panellist">Panellist</option>' in off_debate.text


def test_result_keeps_an_absent_judge_who_was_taken_off_the_debate() -> None:
    """The page still has them, so correcting the marks does not forget them."""
    with http_client() as client:
        _draw_round(client)
        _add_panellist(client, 2, "Rosalind Franklin")
        form = _fill_in_ballots(client) | {"ballots.2.is_absent": "true"}
        _save_result(client, form)
        client.post("/tournaments/schools/debates/1/judges/2/delete").raise_for_status()
        page = client.get("/tournaments/schools/debates/1/wsdc-result")
        correction = (
            form | _mark_team(1, 2, style=32) | {"ballots.1.vote": 2, "revision": 1}
        )
        _save_result(client, correction).raise_for_status()
        result = client.get("/api/v1/debates/1/result").json()

    assert 'name="ballots.2.is_absent" value="true" checked' in page.text
    assert result["absent_judge_ids"] == [2]


def test_walkover_can_be_entered_without_judges() -> None:
    """The page asks for judges before it takes ballots, but not for a walkover."""
    with http_client() as client:
        _draw_round(client)
        client.post("/tournaments/schools/debates/1/judges/1/delete").raise_for_status()
        blank = client.get("/tournaments/schools/debates/1/wsdc-result")
        saved = client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        )
        page = client.get("/tournaments/schools/debates/1/wsdc-result")

    assert "Put judges on the debate" in blank.text
    assert "Zagreb: won 3-0 by walkover" in saved.text
    assert "Manchester: lost 0-3 by walkover" in saved.text
    assert "This debate is saved as a walkover. Absent: Manchester." in page.text
    assert page.text.count(" checked") == 1


def test_walkover_does_not_replace_ballots_saved_since_the_page_opened() -> None:
    with http_client() as client:
        _draw_round(client)
        _save_result(client, _fill_in_ballots(client))
        response = client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "<td>won 3-0 (1-0 cast), 252 points</td>" in response.text
    assert "<td>lost 0-3 by walkover</td>" in response.text
    assert '<button form="walkover">Replace the saved result</button>' in response.text


def test_ballots_do_not_replace_a_walkover_saved_since_the_page_opened() -> None:
    """A walkover has no ballots to compare them with."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        )
        response = _save_result(client, _fill_in_ballots(client))

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "<td>lost 0-3 by walkover</td>" in response.text
    assert "<td>won 3-0 (1-0 cast), 252 points</td>" in response.text
    assert "votes for" not in response.text


def test_walkover_needs_a_team_that_was_absent() -> None:
    """The browser sends no field at all for a box that is not ticked."""
    with http_client() as client:
        _draw_round(client)
        response = client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0},
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "A walkover needs a team that was absent." in response.text


def test_walkover_is_refused_while_there_is_feedback() -> None:
    """The debate must have been held, for somebody to judge the chair."""
    with http_client() as client:
        _draw_round(client)
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 2},
                "judge_id": 1,
                "score": 8,
            },
        ).raise_for_status()
        response = client.post(
            "/tournaments/schools/debates/1/wsdc-result/walkover",
            data={"revision": 0, "absent": 1},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Somebody has given feedback on this debate" in response.text
    assert '/debates/1/feedback" target="_blank">Delete the feedback</a>' in (
        response.text
    )


def test_result_entered_by_mistake_can_be_deleted() -> None:
    """The result page leads to its deletion, and the debate has none afterwards."""
    deletion = "/tournaments/schools/debates/1/result/delete"
    with http_client() as client:
        _draw_round(client)
        _save_result(client, _fill_in_ballots(client))
        result_page = client.get("/tournaments/schools/debates/1/wsdc-result")
        deletion_page = client.get(deletion)
        round_page = client.post(deletion, data={"revision": 1})
        nothing_to_delete = client.get(deletion)

    assert "Delete this result</a>" in result_page.text
    assert "Delete result</button>" in deletion_page.text
    assert "Enter result</a>" in round_page.text
    assert nothing_to_delete.status_code == http.HTTPStatus.NOT_FOUND
