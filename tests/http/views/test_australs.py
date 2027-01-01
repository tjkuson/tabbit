import http
from collections.abc import Mapping

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient) -> None:
    """Add Manchester with speakers 1 to 3, and Zagreb with speakers 4 to 6."""
    client.post(
        "/",
        data={
            "name": "Manchester Australs",
            "slug": "australs",
            "format": "australs",
            "rounds": 1,
        },
    )
    for team in ("Manchester", "Zagreb"):
        client.post(
            "/tournaments/australs/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Ada Lovelace", "Mary Somerville"],
                "institution_ids": ["none", "none", "none"],
            },
        )
    client.post("/tournaments/australs/rooms", data={"names": "Room 3.204"})


def _add_judge(client: TestClient, judge_id: int, name: str, *, role: str) -> None:
    """Add a judge, who gets this ID, and put them on the debate."""
    client.post(
        "/tournaments/australs/judges",
        data={
            "name": name,
            "institution_id": "none",
            "highest_role": "chair",
            "base_score": 8,
        },
    )
    client.post(
        "/tournaments/australs/debates/1/judges",
        data={"judge_id": judge_id, "role": role},
    ).raise_for_status()


def _draw_round(client: TestClient, *, role: str = "chair") -> None:
    """Draw a debate, and put judge 1 on it, who is Dorothy Hodgkin."""
    _add_teams(client)
    client.post("/tournaments/australs/rounds/1/draw").raise_for_status()
    _add_judge(client, 1, "Dorothy Hodgkin", role=role)


def _draw_final(client: TestClient) -> None:
    """Draw a final where Dorothy Hodgkin has yet to hear who won the toss."""
    _add_teams(client)
    client.delete("/api/v1/rounds/1").raise_for_status()
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 2,
            "multiple_breaks": "forbidden",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break", json={"team_ids": [1, 2], "ties": [[1, 2]]}
    )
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
    _add_judge(client, 1, "Dorothy Hodgkin", role="chair")


def _fill_in_ballots(
    client: TestClient,
    votes: Mapping[int, str],
    *,
    debate_id: int = 1,
) -> dict[str, object]:
    """Fill in the page as it is now, with the team that each judge votes for."""
    debate = client.get(f"/api/v1/debates/{debate_id}").json()
    form: dict[str, object] = {
        "revision": debate["revision"],
        "sides.affirmative": debate["team_ids"]["affirmative"],
        "sides.negative": debate["team_ids"]["negative"],
        "speakers.1.first": 1,
        "speakers.1.second": 2,
        "speakers.1.third": 3,
        "speakers.1.reply": 1,
        "speakers.2.first": 4,
        "speakers.2.second": 5,
        "speakers.2.third": 6,
        "speakers.2.reply": 4,
    }
    for judge_id, vote in votes.items():
        for team_id, team in ((1, "Manchester"), (2, "Zagreb")):
            marks = f"ballots.{judge_id}.marks.{team_id}"
            has_vote = team == vote
            if has_vote:
                form[f"ballots.{judge_id}.vote"] = team_id
            form |= {
                f"{marks}.first": 78 if has_vote else 76,
                f"{marks}.second": 77 if has_vote else 75,
                f"{marks}.third": 76 if has_vote else 74,
                f"{marks}.reply": 39 if has_vote else 37.5,
            }
    return form


def _save(client: TestClient, form: Mapping[str, object]) -> httpx2.Response:
    return client.post("/tournaments/australs/debates/1/australs-result", data=form)


def test_saved_result_is_shown_with_the_round_and_can_be_corrected() -> None:
    """The page for it has what was typed before."""
    with http_client() as client:
        _draw_round(client)
        round_page = _save(client, _fill_in_ballots(client, {1: "Manchester"}))
        page = client.get("/tournaments/australs/debates/1/australs-result")
        corrected = _save(
            client,
            _fill_in_ballots(client, {1: "Zagreb"}),
        )

    assert "Manchester: won with 1 vote, 270 points" in round_page.text
    assert 'name="ballots.1.marks.1.first" value="78"' in page.text
    assert 'name="ballots.1.marks.2.reply" value="37.5"' in page.text
    assert '<option value="1" selected>Alan Turing</option>' in page.text
    assert "Zagreb: won with 1 vote, 270 points" in corrected.text


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        pytest.param(
            {"ballots.1.marks.1.first": 81},
            "Dorothy Hodgkin, Manchester, first speech: &#34;81&#34;, not from 70 to "
            "80, in whole marks.",
            id="mark off the scale",
        ),
        pytest.param(
            {"ballots.1.marks.2.reply": ""},
            "Dorothy Hodgkin, Zagreb, reply: no mark, not from 35 to 40, in whole or "
            "half marks.",
            id="missing mark",
        ),
        pytest.param(
            {
                "ballots.1.marks.1.first": 75,
                "ballots.1.marks.1.second": 75,
                "ballots.1.marks.1.third": 75,
                "ballots.1.marks.1.reply": 37.5,
            },
            "Dorothy Hodgkin gives both teams the same total.",
            id="tied ballot",
        ),
        pytest.param(
            {"ballots.1.vote": 2},
            "Dorothy Hodgkin votes for Zagreb, but gives Manchester more marks.",
            id="vote for the team with fewer marks",
        ),
        pytest.param(
            {"speakers.1.second": ""},
            "Manchester has no speaker for: second speech.",
            id="missing speaker",
        ),
        pytest.param(
            {"speakers.1.reply": 3},
            "The first or second speaker of Manchester gives the reply, unless",
            id="reply by the third speaker",
        ),
        pytest.param(
            {"speakers.1.second": 1},
            "Manchester has a speaker with more than two speeches.",
            id="speaker with three speeches",
        ),
        pytest.param(
            {"speakers.1.third": 1, "speakers.1.reply": 2},
            "One speaker of Manchester gives two main speeches. If that is right,",
            id="speaker chosen twice",
        ),
        pytest.param(
            {"iron_person.1": "given"},
            "Manchester is not iron-person, as its main speeches are by three",
            id="iron-person with three speakers",
        ),
    ],
)
def test_page_says_what_to_put_right(change: dict[str, object], reason: str) -> None:
    """Whatever else was typed is still there."""
    with http_client() as client:
        _draw_round(client)
        response = _save(client, _fill_in_ballots(client, {1: "Manchester"}) | change)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert reason in response.text
    assert 'name="ballots.1.marks.1.second" value="7' in response.text


def test_chair_settles_level_votes() -> None:
    """The page does not ask who that is, as the round has it."""
    with http_client() as client:
        _draw_round(client, role="panellist")
        _add_judge(client, 2, "Marie Curie", role="chair")
        response = _save(
            client,
            _fill_in_ballots(client, {1: "Zagreb", 2: "Manchester"}),
        )

    assert "Manchester: won with 1 vote, 270 points" in response.text
    assert "Zagreb: lost with 1 vote, 262.50 points" in response.text


def test_level_votes_need_a_chair() -> None:
    """Neither panellist has a vote that counts for more."""
    with http_client() as client:
        _draw_round(client, role="panellist")
        _add_judge(client, 2, "Marie Curie", role="panellist")
        response = _save(
            client,
            _fill_in_ballots(client, {1: "Zagreb", 2: "Manchester"}),
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "The votes are level, and nobody is in the chair." in response.text


def test_result_saved_elsewhere_is_shown_beside_the_one_typed() -> None:
    """Whoever typed the second one decides which of them is right."""
    with http_client() as client:
        _draw_round(client)
        other_page = _fill_in_ballots(client, {1: "Zagreb"})
        _save(client, _fill_in_ballots(client, {1: "Manchester"}))
        response = _save(client, other_page)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "<td>won with 1 vote, 270 points</td>" in response.text
    assert "<td>78, 77, 76, 39</td>" in response.text
    assert "<td>76, 75, 74, 37.5</td>" in response.text
    assert "Replace the saved result" in response.text


def test_page_asks_for_the_ballot_of_a_judge_who_joined_the_debate() -> None:
    """Judge 2 was put on it after the page was opened."""
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client, {1: "Manchester"})
        _add_judge(client, 2, "Marie Curie", role="panellist")
        response = _save(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Marie Curie was given a vote after you opened the page." in response.text
    assert "Marie Curie, Zagreb, reply: no mark" in response.text


def test_ballots_cannot_be_saved_after_the_last_judge_left() -> None:
    """The judge was taken off the debate after the page was opened."""
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client, {1: "Manchester"})
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "seat", "debate_id": 1, "role": "chair"},
                        "destination": {"type": "unplaced"},
                    },
                ],
            },
        ).raise_for_status()
        response = _save(client, form)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "At least one judge has to give a ballot." in response.text
    assert "Dorothy Hodgkin no longer has a vote in this debate" in response.text
    assert "votes for Manchester." in response.text


def test_page_names_a_judge_who_left_before_giving_a_ballot() -> None:
    """There is nothing of theirs to leave out."""
    with http_client() as client:
        _draw_round(client)
        _add_judge(client, 2, "Marie Curie", role="panellist")
        form = _fill_in_ballots(client, {1: "Manchester"})
        client.post("/tournaments/australs/debates/1/judges/2/delete")
        response = _save(client, form | {"ballots.2.marks.1.first": ""})

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Marie Curie no longer has a vote in this debate." in response.text


def test_ballots_are_out_of_date_once_somebody_else_is_in_the_chair() -> None:
    """The votes are level, so Marie Curie now decides for Zagreb."""
    chair = {"type": "seat", "debate_id": 1, "role": "chair"}
    panellist = {"type": "seat", "debate_id": 1, "role": "panellist"}
    with http_client() as client:
        _draw_round(client)
        _add_judge(client, 2, "Marie Curie", role="panellist")
        votes = {1: "Manchester", 2: "Zagreb"}
        form = _fill_in_ballots(client, votes)
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {"judge_id": 1, "origin": chair, "destination": panellist},
                    {"judge_id": 2, "origin": panellist, "destination": chair},
                ],
            },
        ).raise_for_status()
        refused = _save(client, form)
        saved = _save(client, _fill_in_ballots(client, votes))

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "This debate changed after you opened the page" in refused.text
    assert 'name="ballots.1.marks.1.first" value="78"' in refused.text
    assert "Zagreb: won with 1 vote, 270 points" in saved.text


def test_permission_to_be_iron_person_is_shown_and_can_be_corrected() -> None:
    """Two people do not agree on whether Manchester had it."""
    iron_person = {"speakers.1.third": 1, "speakers.1.reply": 2}
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client, {1: "Manchester"}) | iron_person
        _save(client, form | {"iron_person.1": "given"}).raise_for_status()
        page = client.get("/tournaments/australs/debates/1/australs-result")
        response = _save(client, form | {"iron_person.1": "not_given"})

    assert '<option value="given" selected>Yes, with permission</option>' in page.text
    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Ada Lovelace (iron-person with permission)</td>" in response.text
    assert "Ada Lovelace (iron-person without permission)</td>" in response.text


def test_totals_can_be_checked_before_saving() -> None:
    """They come from the fields as they are, and nothing is saved."""
    totals = "/tournaments/australs/debates/1/australs-result/totals"
    with http_client() as client:
        _draw_round(client)
        form = _fill_in_ballots(client, {1: "Manchester"})
        whole = client.query(totals, data=form)
        unfinished = client.query(totals, data=form | {"ballots.1.marks.2.reply": ""})
        misread = client.query(totals, data=form | {"ballots.1.vote": 2})
        result = client.get("/api/v1/debates/1/result")

    assert "votes for Manchester</p>" in whole.text
    assert "Manchester: won with 1 vote, 270 points" in whole.text
    assert "Zagreb not finished" in unfinished.text
    assert "Manchester 270" in unfinished.text
    assert "no mark" not in unfinished.text
    assert "votes for Zagreb, but gives Manchester more marks." in misread.text
    assert result.status_code == http.HTTPStatus.NOT_FOUND


def test_page_needs_judges_before_there_are_ballots() -> None:
    with http_client() as client:
        _add_teams(client)
        client.post("/tournaments/australs/rounds/1/draw").raise_for_status()
        page = client.get("/tournaments/australs/debates/1/australs-result")

    assert "Put judges on the debate" in page.text
    assert "Save result" not in page.text


def test_final_has_a_toss_before_its_result() -> None:
    """Then every team in it needs three speakers."""
    with http_client() as client:
        _draw_final(client)
        round_page = client.get("/tournaments/australs/rounds/2")
        too_early = client.get("/tournaments/australs/debates/1/australs-result")
        client.post(
            "/tournaments/australs/debates/1/toss",
            data={"first_team_id": 2, "revision": 1},
        ).raise_for_status()
        form = _fill_in_ballots(client, {1: "Zagreb"})
        two_speakers = _save(client, form | {"speakers.1.second": 3})
        three_speakers = _save(client, form)

    assert "Enter toss" in round_page.text
    assert "australs-result" not in round_page.text
    assert too_early.status_code == http.HTTPStatus.CONFLICT
    assert "Manchester needs three speakers" in two_speakers.text
    assert "Zagreb (won with 1 vote, 270 points)" in three_speakers.text


def _add_break(client: TestClient, *, size: int) -> None:
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": size,
            "multiple_breaks": "forbidden",
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def _change_regulations(client: TestClient, **regulations: object) -> None:
    client.patch(
        "/api/v1/tournaments/1",
        json={"regulations": {"format": "australs", **regulations}},
    ).raise_for_status()


@pytest.mark.parametrize(
    ("permission", "reason"),
    [
        pytest.param("given", "No, iron-person in too many rounds", id="too often"),
        pytest.param(
            "not_given",
            "No, iron-person without permission",
            id="without permission",
        ),
    ],
)
def test_break_page_says_that_an_iron_person_team_cannot_break(
    permission: str,
    reason: str,
) -> None:
    """Alan Turing spoke twice for Manchester, which nobody may do here."""
    with http_client() as client:
        _draw_round(client)
        _change_regulations(client, most_iron_person_rounds=0)
        form = _fill_in_ballots(client, {1: "Manchester"})
        iron_person = {
            "speakers.1.third": 1,
            "speakers.1.reply": 2,
            "iron_person.1": permission,
        }
        _save(client, form | iron_person).raise_for_status()
        _add_break(client, size=2)
        page = client.get("/tournaments/australs/breaks/1")

    assert page.text.count(reason) == 1


def test_speaker_who_missed_too_many_rounds_is_listed_as_unranked() -> None:
    """Mary Somerville of Manchester missed the second of two rounds."""
    with http_client() as client:
        _draw_round(client)
        _change_regulations(client, most_missed_rounds=0)
        _save(client, _fill_in_ballots(client, {1: "Manchester"})).raise_for_status()
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        ).raise_for_status()
        client.post("/tournaments/australs/rounds/2/draw").raise_for_status()
        client.post(
            "/tournaments/australs/debates/2/judges",
            data={"judge_id": 1, "role": "chair"},
        ).raise_for_status()
        form = _fill_in_ballots(client, {1: "Manchester"}, debate_id=2)
        client.post(
            "/tournaments/australs/debates/2/australs-result",
            data=form
            | {
                "speakers.1.third": 1,
                "speakers.1.reply": 2,
                "iron_person.1": "given",
            },
        ).raise_for_status()
        page = client.get("/tournaments/australs/speaker-standings")

    assert "Rank by average" in page.text
    assert page.text.count("<td>Unranked</td>") == 1


def _add_teams_from(client: TestClient, *institutions: str) -> None:
    """Add a team from each institution, all of them level as there are no rounds."""
    client.post(
        "/",
        data={
            "name": "Manchester Australs",
            "slug": "australs",
            "format": "australs",
            "rounds": 1,
        },
    )
    client.delete("/api/v1/rounds/1").raise_for_status()
    institution_ids = {
        name: client.post(
            "/api/v1/institutions",
            json={"name": name, "tournament_id": 1},
        ).json()["id"]
        for name in dict.fromkeys(institutions)
    }
    for team_id, institution in enumerate(institutions, start=1):
        client.post(
            "/tournaments/australs/teams",
            data={
                "name": f"{institution} {team_id}",
                "speaker_names": ["Alan Turing", "Ada Lovelace", "Mary Somerville"],
                "institution_ids": [institution_ids[institution]] * 3,
            },
        ).raise_for_status()


def test_break_page_says_which_team_the_institution_cap_keeps_out() -> None:
    """The director put both teams from Manchester before the one from Zagreb."""
    cap = {"type": "institution_cap", "most_teams": 1, "wins_to_replace": 0}
    with http_client() as client:
        _add_teams_from(client, "Manchester", "Manchester", "Zagreb")
        _change_regulations(client, break_rule=cap)
        _add_break(client, size=2)
        proposed = client.get(
            "/tournaments/australs/breaks/1",
            params={"order": [1, 2, 3]},
        )
        made = client.post(
            "/tournaments/australs/breaks/1/break",
            data={"choice": '{"team_ids": [1, 3], "ties": [[1, 2, 3]]}'},
        )

    assert "Kept out by the institution cap: Manchester 2." in proposed.text
    assert "Kept out by the institution cap: Manchester 2." in made.text


def test_other_formats_have_no_page_for_these_ballots() -> None:
    with http_client() as client:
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
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
        client.post("/tournaments/schools/preliminary-draw").raise_for_status()
        page = client.get("/tournaments/schools/debates/1/australs-result")

    assert page.status_code == http.HTTPStatus.NOT_FOUND


def test_british_parliamentary_has_no_settings() -> None:
    """Its rules leave nothing for the tournament to choose."""
    with http_client() as client:
        client.post(
            "/",
            data={
                "name": "Manchester IV",
                "slug": "iv",
                "format": "british_parliamentary",
                "rounds": 1,
            },
        )
        tournament = client.get("/tournaments/iv")
        page = client.get("/tournaments/iv/regulations")
        change = client.post("/tournaments/iv/regulations", data=_settings())

    assert "/regulations" not in tournament.text
    assert page.status_code == http.HTTPStatus.NOT_FOUND
    assert change.status_code == http.HTTPStatus.NOT_FOUND


def _settings(**changes: object) -> dict[str, object]:
    return {
        "substantive.lowest": 70,
        "substantive.highest": 80,
        "substantive.step": "whole_marks",
        "reply.lowest": 35,
        "reply.highest": 40,
        "reply.step": "half_marks",
        "team_ranking": "wins",
        "pull_up": "best_team",
        "break_rule": "institution_cap",
        "most_teams": 3,
        "wins_to_replace": 5,
        "most_iron_person_rounds": 3,
        "most_missed_rounds": 3,
        **changes,
    }


def test_settings_can_be_changed() -> None:
    """They start as the constitution has them."""
    with http_client() as client:
        _add_teams(client)
        usual = client.get("/tournaments/australs/regulations")
        page = client.post(
            "/tournaments/australs/regulations",
            data=_settings(
                team_ranking="win_ratio",
                pull_up="least_pulled_up",
                break_rule="best_teams",
                most_iron_person_rounds=4,
                most_missed_rounds=2,
            ),
        )
        regulations = client.get("/api/v1/tournaments/1").json()["regulations"]

    assert '<option value="wins" selected>' in usual.text
    assert '<option value="best_team" selected>' in usual.text
    assert '<option value="institution_cap" selected>' in usual.text
    assert '<option value="win_ratio" selected>' in page.text
    assert '<option value="least_pulled_up" selected>' in page.text
    assert '<option value="best_teams" selected>' in page.text
    assert regulations["team_ranking"] == "win_ratio"
    assert regulations["pull_up"] == "least_pulled_up"
    assert regulations["break_rule"] == {"type": "best_teams"}
    assert regulations["most_iron_person_rounds"] == 4
    assert regulations["most_missed_rounds"] == 2


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param(
            {"reply.lowest": 41},
            "The lowest mark cannot be above the highest.",
            id="lowest above highest",
        ),
        pytest.param(
            {
                "substantive.lowest": 80,
                "reply.lowest": 40,
            },
            "Judges would have to give every team the same marks.",
            id="one total",
        ),
        pytest.param(
            {"substantive.lowest": 79},
            "Judges have given marks that would not be on the scale.",
            id="marks given",
        ),
    ],
)
def test_page_says_why_settings_are_not_saved(
    changes: dict[str, object],
    reason: str,
) -> None:
    """There is a result, so the marks in it have to stay on the scale."""
    with http_client() as client:
        _draw_round(client)
        _save(client, _fill_in_ballots(client, {1: "Manchester"})).raise_for_status()
        response = client.post(
            "/tournaments/australs/regulations",
            data=_settings() | changes,
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert reason in response.text


def test_break_rule_stays_once_an_elimination_round_is_drawn() -> None:
    """The teams in it broke by that rule."""
    with http_client() as client:
        _draw_final(client)
        response = client.post(
            "/tournaments/australs/regulations",
            data=_settings(break_rule="best_teams"),
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "An elimination round has teams that broke by the current rules." in (
        response.text
    )
