import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _hold_debate(client: TestClient) -> None:
    """Hold round 1's one debate, with judges 1 to 3 as chair, panellist, and trainee.

    Manchester A, which is team 1, comes first.
    """
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 2,
            "format": "british_parliamentary",
        },
    )
    client.post("/tournaments/iv/rooms", data={"names": "Room 3.204"})
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Ada Lovelace", "Alan Turing"],
                "institution_ids": ["none", "none"],
            },
        )
    client.post("/tournaments/iv/rounds/1/draw").raise_for_status()
    for judge_id, (judge, role) in enumerate(
        (
            ("Emmeline Pankhurst", "chair"),
            ("Dorothy Hodgkin", "panellist"),
            ("Rosalind Franklin", "trainee"),
        ),
        start=1,
    ):
        client.post(
            "/tournaments/iv/judges",
            data={
                "name": judge,
                "institution_id": "none",
                "highest_role": role,
                "base_score": 5,
            },
        )
        client.post(
            "/tournaments/iv/debates/1/judges",
            data={"judge_id": judge_id, "role": role},
        )
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    speeches_of = {
        1: [{"speaker_id": 1, "points": 85}, {"speaker_id": 2, "points": 85}],
        2: [{"speaker_id": 3, "points": 84}, {"speaker_id": 4, "points": 84}],
        3: [{"speaker_id": 5, "points": 83}, {"speaker_id": 6, "points": 83}],
        4: [{"speaker_id": 7, "points": 82}, {"speaker_id": 8, "points": 82}],
    }
    speeches = {
        position: speeches_of[team_id] for position, team_id in team_ids.items()
    }
    positions = {team_id: position for position, team_id in team_ids.items()}
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [positions[team_id] for team_id in speeches_of],
            "speeches": speeches,
        },
    ).raise_for_status()


def test_feedback_is_entered_and_shown_with_the_result_of_its_team() -> None:
    """The pages of its debate, its round, and both of its judges show it."""
    with http_client() as client:
        _hold_debate(client)
        debate_page = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"team","team_id":1},"judge_id":1}',
                "score": 8,
                "comments": "Clear.",
            },
        )
        client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"judge","judge_id":2},"judge_id":1}',
                "score": 7,
            },
        )
        round_page = client.get("/tournaments/iv/rounds/1/feedback")
        chair_page = client.get("/tournaments/iv/judges/1")
        panellist_page = client.get("/tournaments/iv/judges/2")

    chair = '<a href="http://testserver/tournaments/iv/judges/1">Emmeline Pankhurst</a>'
    from_team = (
        "<td>Manchester A</td> <td>1st, 170 points</td> "
        f"<td>{chair} (chair)</td> <td>8</td> <td>Clear.</td>"
    )
    from_judge = (
        '<td><a href="http://testserver/tournaments/iv/judges/2">Dorothy Hodgkin</a>'
        f" (panellist)</td> <td>{chair} (chair)</td> <td>7</td>"
    )
    round_text = " ".join(round_page.text.split())
    chair_text = " ".join(chair_page.text.split())
    panellist_text = " ".join(panellist_page.text.split())
    assert "Manchester A on Emmeline Pankhurst (chair): 8. Clear." in debate_page.text
    assert from_team in round_text
    assert from_judge in round_text
    assert from_team in chair_text
    assert from_judge in chair_text
    assert "<h2>Feedback given</h2>" not in chair_text
    assert from_judge in panellist_text.split("<h2>Feedback given</h2>")[1]


def test_debate_page_offers_the_feedback_that_the_tournament_takes() -> None:
    """Teams give none on the trainee, and a wing gives it on the chair alone."""
    with http_client() as client:
        _hold_debate(client)
        page = client.get("/tournaments/iv/debates/1/feedback")

    assert (
        '<option value="{&#34;giver&#34;:{&#34;type&#34;:&#34;team&#34;,'
        '&#34;team_id&#34;:1},&#34;judge_id&#34;:1}">'
        "Manchester A on Emmeline Pankhurst (chair)</option>"
    ) in page.text
    assert ">Manchester A on Dorothy Hodgkin (panellist)</option>" in page.text
    assert "Manchester A on Rosalind Franklin (trainee)" not in page.text
    assert page.text.count(">Dorothy Hodgkin (panellist) on ") == 1


def test_feedback_that_has_been_entered_is_not_offered_or_overwritten() -> None:
    """The second form is from a page that was opened before the first was sent.

    What was typed into it stays there.
    """
    with http_client() as client:
        _hold_debate(client)
        path = '{"giver":{"type":"team","team_id":1},"judge_id":1}'
        page = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={"path": path, "score": 8, "comments": "Clear."},
        )
        again = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={"path": path, "score": 3, "comments": "Missed the extension."},
        )
        saved = client.get("/api/v1/feedback/1").json()

    assert ">Manchester A on Emmeline Pankhurst (chair)</option>" not in page.text
    assert ">Manchester A on Dorothy Hodgkin (panellist)</option>" in page.text
    assert again.status_code == http.HTTPStatus.CONFLICT
    assert (
        "The feedback from Manchester A on Emmeline Pankhurst has not been saved. "
        "It has already been entered."
    ) in again.text
    assert ">Missed the extension.</textarea>" in again.text
    assert (saved["score"], saved["comments"]) == (8, "Clear.")


def test_feedback_that_is_no_longer_taken_is_marked_and_left_out_of_the_mean() -> None:
    """The panellist became a trainee after Manchester A gave feedback on them."""
    with http_client() as client:
        _hold_debate(client)
        client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"team","team_id":1},"judge_id":2}',
                "score": 8,
            },
        )
        client.post("/tournaments/iv/debates/1/judges/2/role", data={"role": "trainee"})
        debate_page = client.get("/tournaments/iv/debates/1/feedback")
        judges_page = client.get("/tournaments/iv/judges")

    judges_text = " ".join(judges_page.text.split())
    assert "on Dorothy Hodgkin (trainee): 8 (not taken)" in debate_page.text
    assert judges_text.count("<td>None</td> <td>None</td>") == 3


def test_judge_with_feedback_is_not_taken_off_their_debate_from_a_page() -> None:
    """The panellist gave feedback on the chair, and the trainee has none."""
    with http_client() as client:
        _hold_debate(client)
        client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"judge","judge_id":2},"judge_id":1}',
                "score": 7,
            },
        )
        page = client.get("/tournaments/iv/rounds/1/draw/judges")
        response = client.post("/tournaments/iv/debates/1/judges/2/delete")

    assert "Take Emmeline Pankhurst off" not in page.text
    assert "Take Dorothy Hodgkin off" not in page.text
    assert "Take Rosalind Franklin off" in page.text
    assert response.status_code == http.HTTPStatus.CONFLICT


def test_draw_says_when_its_round_is_closed() -> None:
    """A chair reads the draw to know whether to tell the teams the result."""
    with http_client() as client:
        _hold_debate(client)
        open_draw = client.get("/tournaments/iv/rounds/1/draw")
        client.post(
            "/tournaments/iv/rounds/1/adjudication",
            data={"adjudication": "closed"},
        )
        closed_draw = client.get("/tournaments/iv/rounds/1/draw")

    assert "This is a closed round." not in open_draw.text
    assert "This is a closed round." in closed_draw.text


def test_round_and_debate_list_the_feedback_that_is_still_to_enter() -> None:
    """Feedback from Manchester A and from the chair on the panellist has come in."""
    with http_client() as client:
        _hold_debate(client)
        client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"team","team_id":1},"judge_id":1}',
                "score": 8,
            },
        )
        debate_page = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"judge","judge_id":1},"judge_id":2}',
                "score": 7,
            },
        )
        round_page = client.get("/tournaments/iv/rounds/1")
        feedback_page = client.get("/tournaments/iv/rounds/1/feedback")

    in_round = feedback_page.text.split("Feedback to enter")[1].split("From teams")[0]
    in_debate = debate_page.text.split("Feedback to enter")[1].split("Enter feedback")[
        0
    ]
    assert "6 to enter." in round_page.text
    assert "Manchester A on a judge" not in in_round
    assert "Imperial A on a judge who delivered the adjudication" in in_round
    assert "Emmeline Pankhurst on Dorothy Hodgkin" not in in_round
    assert "Emmeline Pankhurst on Rosalind Franklin" in in_round
    assert "Manchester A on a judge" not in in_debate
    assert "Imperial A on a judge who delivered the adjudication" in in_debate


def test_judges_page_shows_the_mean_of_the_feedback_on_each_judge() -> None:
    """Two teams gave the chair 8 and 5, and the panellist gave them 7."""
    with http_client() as client:
        _hold_debate(client)
        for path, score in (
            ('{"giver":{"type":"team","team_id":1},"judge_id":1}', 8),
            ('{"giver":{"type":"team","team_id":2},"judge_id":1}', 5),
            ('{"giver":{"type":"judge","judge_id":2},"judge_id":1}', 7),
        ):
            client.post(
                "/tournaments/iv/debates/1/feedback",
                data={"path": path, "score": score},
            )
        page = client.get("/tournaments/iv/judges")

    text = " ".join(page.text.split())
    assert "<td>6.5 (2 pieces)</td> <td>7.0 (1 piece)</td>" in text
    assert "<td>None</td> <td>None</td>" in text


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            '{"giver":{"type":"team","team_id":1},"judge_id":1}',
            id="from-team",
        ),
        pytest.param(
            '{"giver":{"type":"judge","judge_id":2},"judge_id":1}',
            id="from-judge",
        ),
    ],
)
def test_feedback_is_deleted_from_the_page_of_its_debate(path: str) -> None:
    """The page offers to delete each piece of feedback that it lists."""
    delete_url = "/tournaments/iv/debates/1/feedback/1/delete"
    with http_client() as client:
        _hold_debate(client)
        added = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={"path": path, "score": 8},
        )
        deleted = client.post(delete_url)

    assert delete_url in added.text
    assert "on Emmeline Pankhurst (chair): 8" in added.text
    assert "on Emmeline Pankhurst (chair): 8" not in deleted.text


def test_feedback_is_only_deleted_from_the_page_of_its_own_debate() -> None:
    """Debate 2 is in round 2, and the feedback is in debate 1."""
    with http_client() as client:
        _hold_debate(client)
        client.post("/tournaments/iv/rounds/2/draw").raise_for_status()
        client.post(
            "/tournaments/iv/debates/1/feedback",
            data={
                "path": '{"giver":{"type":"team","team_id":1},"judge_id":1}',
                "score": 8,
            },
        )
        response = client.post("/tournaments/iv/debates/2/feedback/1/delete")
        kept = client.get("/api/v1/feedback/1")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert kept.status_code == http.HTTPStatus.OK


@pytest.mark.parametrize(
    "path",
    [
        pytest.param(
            '{"giver":{"type":"judge","judge_id":1},"judge_id":2}',
            id="on-judge-who-left-the-debate",
        ),
        pytest.param(
            '{"giver":{"type":"judge","judge_id":2},"judge_id":1}',
            id="from-judge-who-left-the-debate",
        ),
        pytest.param(
            '{"giver":{"type":"team","team_id":1},"judge_id":3}',
            id="from-team-on-trainee",
        ),
    ],
)
def test_page_saves_only_the_feedback_that_it_offers(path: str) -> None:
    """The panellist came off the debate after the page offered them.

    The page never offers feedback from a team on a trainee.
    """
    with http_client() as client:
        _hold_debate(client)
        client.post("/tournaments/iv/debates/1/judges/2/delete")
        response = client.post(
            "/tournaments/iv/debates/1/feedback",
            data={"path": path, "score": 8},
        )
        feedback = client.get("/api/v1/feedback", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert feedback == []


def test_round_is_closed_from_its_page_before_it_is_drawn() -> None:
    """A tournament knows which of its rounds are closed before they are held."""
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
        page = client.post(
            "/tournaments/iv/rounds/1/adjudication",
            data={"adjudication": "closed"},
        )

    assert '<option value="closed" selected>' in page.text


def test_round_has_no_feedback_page_until_it_is_drawn() -> None:
    """Round 1 has no debates to give feedback in."""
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
        response = client.get("/tournaments/iv/rounds/1/feedback")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_expectations_are_changed_from_their_page() -> None:
    """The page shows the expectations as the API gives them."""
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
        expectations = {
            "from_teams": "accepted",
            "chair_on_panellist": "expected",
            "chair_on_trainee": "accepted",
            "panellist_on_chair": "expected",
            "panellist_on_panellist": "accepted",
            "panellist_on_trainee": "not_taken",
            "trainee_on_chair": "accepted",
            "trainee_on_panellist": "not_taken",
            "trainee_on_trainee": "expected",
        }
        page = client.post("/tournaments/iv/feedback-expectations", data=expectations)
        tournament = client.get("/api/v1/tournaments/1").json()

    assert tournament["feedback_expectations"] == expectations
    assert page.text.count('<option value="accepted" selected>') == 4
