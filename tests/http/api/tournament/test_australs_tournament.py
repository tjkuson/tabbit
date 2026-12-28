import http
from collections.abc import Mapping
from collections.abc import Sequence

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *institutions: str) -> None:
    """Add a team from each institution, with three speakers, and what a round needs.

    The first team has speakers 1 to 3, the second has 4 to 6, and so on.
    """
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester Australs",
            "slug": "australs",
            "regulations": {"format": "australs"},
        },
    )
    institution_ids = {
        name: client.post(
            "/api/v1/institutions",
            json={"name": name, "tournament_id": 1},
        ).json()["id"]
        for name in dict.fromkeys(institutions)
    }
    for team_id, institution in enumerate(institutions, start=1):
        client.post(
            "/api/v1/teams",
            json={"name": f"{institution} {team_id}", "tournament_id": 1},
        )
        for speaker in ("Ada", "Alan", "Emmeline"):
            client.post(
                "/api/v1/speakers",
                json={
                    "name": speaker,
                    "team_id": team_id,
                    "institution_id": institution_ids[institution],
                },
            )
    for number in range(1, len(institutions) // 2 + 1):
        client.post("/api/v1/rooms", json={"name": f"{number}", "tournament_id": 1})
        client.post(
            "/api/v1/judges",
            json={
                "name": f"Judge {number}",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        )


def _draw_round(client: TestClient, sequence: int) -> httpx2.Response:
    client.post(
        "/api/v1/rounds",
        json={
            "name": f"Round {sequence}",
            "sequence": sequence,
            "tournament_id": 1,
        },
    )
    return client.post(f"/api/v1/rounds/{sequence}/draw")


def _hold_round(
    client: TestClient,
    sequence: int,
    *pairs: tuple[int, int],
    marks: Mapping[int, int],
    iron_person: Mapping[int, str] = frozendict(),
) -> None:
    """Hold a round where these teams meet, each with its mark for every main speech.

    Replies get half. `iron_person` says whether each team without its first speaker
    had permission.
    """
    drawn = _draw_round(client, sequence).json()
    debates = client.patch(
        f"/api/v1/rounds/{sequence}/draw/teams",
        json={
            "debates": [
                {
                    "debate_id": debate["id"],
                    "revision": debate["revision"],
                    "team_ids": {"affirmative": affirmative, "negative": negative},
                }
                for debate, (affirmative, negative) in zip(drawn, pairs, strict=True)
            ],
        },
    ).json()
    client.patch(
        f"/api/v1/rounds/{sequence}/draw/judges",
        json={
            "moves": [
                {
                    "judge_id": judge_id,
                    "origin": {"type": "unplaced"},
                    "destination": {
                        "type": "seat",
                        "debate_id": debate["id"],
                        "role": "chair",
                    },
                }
                for judge_id, debate in enumerate(debates, start=1)
            ],
        },
    ).raise_for_status()
    with_judges = client.get(
        "/api/v1/debates",
        params={"tournament_id": 1, "round_id": sequence},
    ).json()
    for debate in with_judges:
        [chair] = debate["judges"]
        affirmative = debate["team_ids"]["affirmative"]
        negative = debate["team_ids"]["negative"]
        has_affirmative_won = marks[affirmative] > marks[negative]
        ballot = {
            "judge_id": chair["judge_id"],
            "vote": "affirmative" if has_affirmative_won else "negative",
            "marks": {
                side: {
                    "substantive": [marks[team_id]] * 3,
                    "reply": marks[team_id] / 2,
                }
                for side, team_id in debate["team_ids"].items()
            },
        }
        client.put(
            f"/api/v1/debates/{debate['id']}/result",
            json={
                "type": "australs_panel_decision",
                "revision": debate["revision"],
                "speakers": {
                    side: _list_speakers(client, team_id, iron_person)
                    for side, team_id in debate["team_ids"].items()
                },
                "ballots": [ballot],
            },
        ).raise_for_status()


def _list_speakers(
    client: TestClient,
    team_id: int,
    iron_person: Mapping[int, str],
) -> dict[str, object]:
    speakers = client.get(
        "/api/v1/speakers",
        params={"tournament_id": 1, "team_id": team_id},
    ).json()
    first, second, third = (speaker["id"] for speaker in speakers)
    if team_id in iron_person:
        return {
            "substantive": [third, second, second],
            "reply": third,
            "iron_person_permission": iron_person[team_id],
        }
    else:
        return {"substantive": [first, second, third], "reply": first}


def _add_break(
    client: TestClient,
    *,
    excluded_team_ids: Sequence[int] = (),
) -> None:
    """Add a break of two teams."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": 2,
            "multiple_breaks": "forbidden",
            "eligibility": {"type": "every_team"},
            "excluded_team_ids": excluded_team_ids,
        },
    ).raise_for_status()


def _draw_final(client: TestClient) -> None:
    """Draw a final between the first two teams that were added."""
    _add_break(client)
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": [1, 2], "ties": [[1, 2]]},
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


def _change(client: TestClient, **regulations: object) -> httpx2.Response:
    return client.patch(
        "/api/v1/tournaments/1",
        json={"regulations": {"format": "australs", **regulations}},
    )


def test_tournament_starts_with_what_the_constitution_says() -> None:
    """A director can change any of it, and the rest stays as it was."""
    scale = {"lowest": 60, "highest": 90, "step": "half_marks"}
    with http_client() as client:
        _add_teams(client)
        usual = client.get("/api/v1/tournaments/1").json()["regulations"]
        for change in (
            {"substantive_marks": scale},
            {"reply_marks": scale},
            {"team_ranking": "win_ratio"},
            {"pull_up": "least_pulled_up"},
            {"break_rule": {"type": "best_teams"}},
            {"most_iron_person_rounds": 4},
            {"most_missed_rounds": 2},
        ):
            _change(client, **change).raise_for_status()
        changed = client.get("/api/v1/tournaments/1").json()["regulations"]

    assert usual == {
        "format": "australs",
        "substantive_marks": {"lowest": 70, "highest": 80, "step": "whole_marks"},
        "reply_marks": {"lowest": 35, "highest": 40, "step": "half_marks"},
        "team_ranking": "wins",
        "pull_up": "best_team",
        "break_rule": {
            "type": "institution_cap",
            "most_teams": 3,
            "wins_to_replace": 5,
        },
        "most_iron_person_rounds": 3,
        "most_missed_rounds": 3,
    }
    assert changed == {
        "format": "australs",
        "substantive_marks": scale,
        "reply_marks": scale,
        "team_ranking": "win_ratio",
        "pull_up": "least_pulled_up",
        "break_rule": {"type": "best_teams"},
        "most_iron_person_rounds": 4,
        "most_missed_rounds": 2,
    }


@pytest.mark.parametrize(
    ("change", "status_code"),
    [
        pytest.param(
            {"substantive_marks": {"lowest": 78, "highest": 79, "step": "whole_marks"}},
            http.HTTPStatus.OK,
            id="allows them all",
        ),
        pytest.param(
            {"substantive_marks": {"lowest": 79, "highest": 90, "step": "whole_marks"}},
            http.HTTPStatus.CONFLICT,
            id="does not allow a main speech",
        ),
        pytest.param(
            {"reply_marks": {"lowest": 35, "highest": 40, "step": "whole_marks"}},
            http.HTTPStatus.CONFLICT,
            id="does not allow a reply",
        ),
    ],
)
def test_scale_can_change_if_it_allows_the_marks_that_judges_have_given(
    change: Mapping[str, object],
    status_code: http.HTTPStatus,
) -> None:
    """The judge gave main speeches 78 and 79, and replies 39 and 39.5."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(client, 1, (1, 2), marks={1: 79, 2: 78})
        response = _change(client, **change)

    assert response.status_code == status_code


def test_scale_that_cannot_give_teams_different_totals_is_refused() -> None:
    """Each range of one mark could be allowed if the other had more."""
    one_mark = {"lowest": 75, "highest": 75, "step": "whole_marks"}
    regulations = {"format": "australs", "substantive_marks": one_mark}
    with http_client() as client:
        _add_teams(client)
        first = _change(client, substantive_marks=one_mark)
        second = _change(client, reply_marks=one_mark)
        added = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zagreb",
                "regulations": {**regulations, "reply_marks": one_mark},
            },
        )

    assert first.status_code == http.HTTPStatus.OK
    assert second.status_code == http.HTTPStatus.CONFLICT
    assert second.json()["type"] == "/problems/totals-cannot-differ"
    assert added.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "give every team the same marks" in added.text


def test_break_keeps_the_rules_that_it_was_made_by() -> None:
    """The final is between the teams that broke."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(client, 1, (1, 2), marks={1: 79, 2: 78})
        _draw_final(client)
        break_rule = _change(client, break_rule={"type": "best_teams"})
        team_ranking = _change(client, team_ranking="win_ratio")
        iron_person_rounds = _change(client, most_iron_person_rounds=4)
        pull_up = _change(client, pull_up="least_pulled_up")

    assert break_rule.status_code == http.HTTPStatus.CONFLICT
    assert break_rule.json()["type"] == "/problems/break-rule-in-use"
    assert team_ranking.json()["type"] == "/problems/break-rule-in-use"
    assert iron_person_rounds.json()["type"] == "/problems/break-rule-in-use"
    assert pull_up.status_code == http.HTTPStatus.OK


def test_later_rounds_pair_teams_that_have_won_as_often() -> None:
    """Teams 1 and 2 won, and teams 3 and 4 lost."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb")
        _hold_round(client, 1, (1, 3), (2, 4), marks={1: 79, 2: 78, 3: 77, 4: 76})
        debates = _draw_round(client, 2).json()

    assert len(debates) == 2
    assert {1, 2} in [set(debate["team_ids"].values()) for debate in debates]


def test_round_waits_for_the_results_of_the_one_before() -> None:
    """They decide which teams meet."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _draw_round(client, 1).raise_for_status()
        response = _draw_round(client, 2)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/earlier-round-unfinished"


def test_teams_and_speakers_are_ranked_by_what_the_judges_gave_them() -> None:
    """Replies have standings of their own."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(client, 1, (1, 2), marks={1: 79, 2: 78})
        teams = client.get("/api/v1/tournaments/1/team-standings").json()
        speakers = client.get("/api/v1/tournaments/1/speaker-standings").json()
        replies = client.get("/api/v1/tournaments/1/reply-standings").json()

    assert teams[0] == {
        "rank": 1,
        "team_id": 1,
        "debate_count": 1,
        "scores": [
            {"measure": "wins", "value": 1},
            {"measure": "speaker_points", "value": 276.5},
            {"measure": "head_to_head", "value": 0},
            {"measure": "opponents_speaker_points", "value": 273},
            {"measure": "opponents_wins", "value": 0},
        ],
    }
    assert [(entry["rank"], entry["speaker_id"]) for entry in speakers] == [
        (1, 1),
        (1, 2),
        (1, 3),
        (4, 4),
        (4, 5),
        (4, 6),
    ]
    assert replies[0] == {
        "type": "ranked",
        "rank": 1,
        "speaker_id": 1,
        "ranked_by": "average",
        "total": 39.5,
        "average": 39.5,
        "marks": [{"round_id": 1, "debate_id": 1, "mark": 39.5}],
    }


def test_debate_counts_once_it_is_decided() -> None:
    """The second round has been drawn, but it has no results."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(client, 1, (1, 2), marks={1: 79, 2: 78})
        teams = client.get("/api/v1/tournaments/1/team-standings").json()
        speakers = client.get("/api/v1/tournaments/1/speaker-standings").json()
        _draw_round(client, 2).raise_for_status()
        teams_after = client.get("/api/v1/tournaments/1/team-standings").json()
        speakers_after = client.get("/api/v1/tournaments/1/speaker-standings").json()

    assert teams_after == teams
    assert speakers_after == speakers


def test_speaker_who_missed_more_than_three_rounds_has_no_rank() -> None:
    """Ada gave a speech in the first of five rounds."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(client, 1, (1, 2), marks={1: 79, 2: 78})
        for sequence in range(2, 6):
            _hold_round(
                client,
                sequence,
                (1, 2),
                marks={1: 79, 2: 78},
                iron_person={1: "given"},
            )
        speakers = client.get("/api/v1/tournaments/1/speaker-standings").json()

    [ada] = [entry for entry in speakers if entry["speaker_id"] == 1]
    assert ada["type"] == "unranked"
    assert ada["average"] == 79


def test_team_that_often_lacked_a_speaker_cannot_break() -> None:
    """Alan spoke twice for Manchester in four rounds. The fifth has no results yet."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        for sequence in range(1, 5):
            _hold_round(
                client,
                sequence,
                (1, 2),
                marks={1: 79, 2: 78},
                iron_person={1: "given"},
            )
        _draw_round(client, 5).raise_for_status()
        _add_break(client)
        [manchester, _] = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert manchester["standing"]["team_id"] == 1
    assert manchester["type"] == "too_many_iron_person_rounds"


def test_team_that_lacked_a_speaker_without_permission_cannot_break() -> None:
    """Once is enough. It keeps its win."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Zagreb")
        _hold_round(
            client,
            1,
            (1, 2),
            marks={1: 79, 2: 78},
            iron_person={1: "not_given"},
        )
        _add_break(client)
        [manchester, _] = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert manchester["type"] == "iron_person_without_permission"
    assert manchester["standing"]["team_id"] == 1
    assert {"measure": "wins", "value": 1} in manchester["standing"]["scores"]


def test_ties_are_broken_between_teams_that_can_break() -> None:
    """Teams 1 to 3 are level, and team 1 beat team 2. Team 3 cannot break."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb")
        _hold_round(client, 1, (1, 2), (3, 4), marks={1: 76, 2: 75, 3: 76, 4: 74})
        _hold_round(client, 2, (2, 3), (4, 1), marks={2: 76, 3: 75, 4: 76, 1: 75})
        _add_break(client, excluded_team_ids=[3])
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    [first, *_] = [entry["standing"] for entry in eligible]
    assert first["team_id"] == 1
    assert {"measure": "head_to_head", "value": 1} in first["scores"]


def test_break_is_out_of_date_once_a_corrected_mark_makes_teams_level() -> None:
    """Nobody chose between teams 1 and 2, as team 1 was better."""
    with http_client() as client:
        _add_teams(client, "Manchester", "Imperial", "Oxford", "Zagreb")
        _hold_round(client, 1, (1, 3), (2, 4), marks={1: 77, 2: 76, 3: 75, 4: 75})
        _draw_final(client)
        client.delete("/api/v1/rounds/2/draw").raise_for_status()
        result = client.get("/api/v1/debates/1/result").json()
        [ballot] = result["ballots"]
        ballot["marks"]["affirmative"] = {"substantive": [76, 76, 76], "reply": 38}
        client.put("/api/v1/debates/1/result", json=result).raise_for_status()
        made = client.get("/api/v1/break-categories/1/break").json()
        final = client.post("/api/v1/rounds/2/draw")

    assert made["team_ids"] == [1, 2]
    assert made["follows_standings"] is False
    assert final.status_code == http.HTTPStatus.CONFLICT
    assert final.json()["type"] == "/problems/breaks-out-of-date"


def test_teams_over_the_cap_make_way_for_others() -> None:
    """The first two teams are from Manchester, and only one of those can break."""
    cap = {"type": "institution_cap", "most_teams": 1, "wins_to_replace": 0}
    url = "/api/v1/break-categories/1/break"
    with http_client() as client:
        _add_teams(client, "Manchester", "Manchester", "Zagreb", "Oxford")
        _hold_round(client, 1, (1, 3), (2, 4), marks={1: 79, 2: 78, 3: 77, 4: 76})
        _add_break(client)
        _change(client, break_rule=cap).raise_for_status()
        made = client.put(url, json={"team_ids": [1, 3], "ties": []}).json()
        _change(client, break_rule={"type": "best_teams"}).raise_for_status()
        without_cap = client.get(url).json()
        proposal = client.get(f"{url}/proposal").json()

    assert made["team_ids"] == [1, 3]
    assert made["passed_over_team_ids"] == [2]
    assert without_cap == made | {"follows_standings": False}
    assert proposal["team_ids"] == [1, 2]


def test_choice_between_level_teams_is_kept_when_the_cap_goes() -> None:
    """All three are level. The director put both teams from Manchester first."""
    cap = {"type": "institution_cap", "most_teams": 1, "wins_to_replace": 0}
    url = "/api/v1/break-categories/1/break"
    with http_client() as client:
        _add_teams(client, "Manchester", "Manchester", "Zagreb")
        _change(client, break_rule=cap).raise_for_status()
        _add_break(client)
        with_cap = client.put(
            url,
            json={"team_ids": [1, 3], "ties": [[1, 2, 3]]},
        ).json()
        _change(client, break_rule={"type": "best_teams"}).raise_for_status()
        made_again = client.put(
            url,
            json={"team_ids": [1, 2], "ties": with_cap["ties"]},
        ).json()

    assert with_cap == {
        "team_ids": [1, 3],
        "passed_over_team_ids": [2],
        "ties": [[1, 2, 3]],
        "follows_standings": True,
    }
    assert made_again == with_cap | {"team_ids": [1, 2], "passed_over_team_ids": []}


def test_deleting_a_team_does_not_change_who_was_passed_over() -> None:
    """The break has to be deleted first, and the next one is worked out afresh."""
    cap = {"type": "institution_cap", "most_teams": 1, "wins_to_replace": 0}
    with http_client() as client:
        _add_teams(client, "Manchester", "Manchester", "Zagreb")
        _change(client, break_rule=cap).raise_for_status()
        _add_break(client)
        made = client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 3], "ties": [[1, 2, 3]]},
        ).json()
        response = client.delete("/api/v1/teams/2")
        saved = client.get("/api/v1/break-categories/1/break").json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/team-in-break"
    assert saved == made
