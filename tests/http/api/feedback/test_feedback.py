import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_debate(client: TestClient) -> None:
    """Draw round 1's one debate, with judges 1 to 3 as chair, panellist, and trainee.

    Each team has one speaker, who has their team's ID.
    """
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "manchesteriv"},
    )
    for team_id, team in enumerate(
        ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"),
        start=1,
    ):
        client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada Lovelace", "team_id": team_id, "institution_id": None},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    client.post("/api/v1/rounds/1/draw").raise_for_status()
    seats = []
    for judge_id, (name, role) in enumerate(
        (
            ("Emmeline Pankhurst", "chair"),
            ("Dorothy Hodgkin", "panellist"),
            ("Rosalind Franklin", "trainee"),
        ),
        start=1,
    ):
        client.post(
            "/api/v1/judges",
            json={
                "name": name,
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": role,
                "base_score": 5,
            },
        )
        seats.append(
            {
                "judge_id": judge_id,
                "origin": {"type": "unplaced"},
                "destination": {"type": "seat", "debate_id": 1, "role": role},
            },
        )
    client.patch("/api/v1/rounds/1/draw/judges", json={"moves": seats})


def _save_ballot(client: TestClient) -> None:
    team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
    points = {
        "opening_government": 80,
        "opening_opposition": 75,
        "closing_government": 70,
        "closing_opposition": 65,
    }
    speeches = {
        position: [{"speaker_id": team_id, "points": points[position]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/ballot",
        json={"type": "preliminary", "revision": 0, "speeches": speeches},
    ).raise_for_status()


def test_feedback_is_listed_for_its_debate_its_round_and_its_judges() -> None:
    """A team and the chair give it on the panellist, and the trainee on the chair."""
    with http_client() as client:
        _draw_debate(client)
        saved = client.put(
            "/api/v1/debates/1/feedback-from-teams/3/2",
            json={"score": 8, "comments": "Explained the call clearly."},
        )
        client.put("/api/v1/debates/1/feedback-from-judges/1/2", json={"score": 6})
        client.put("/api/v1/debates/1/feedback-from-judges/3/1", json={"score": 9})
        teams_in_debate = client.get("/api/v1/debates/1/feedback-from-teams").json()
        teams_in_round = client.get("/api/v1/rounds/1/feedback-from-teams").json()
        teams_on_panellist = client.get("/api/v1/judges/2/feedback-from-teams").json()
        judges_in_debate = client.get("/api/v1/debates/1/feedback-from-judges").json()
        judges_in_round = client.get("/api/v1/rounds/1/feedback-from-judges").json()
        judges_on_chair = client.get("/api/v1/judges/1/feedback-from-judges").json()
        given_by_chair = client.get("/api/v1/judges/1/feedback-given").json()

    from_team = {
        "debate_id": 1,
        "round_id": 1,
        "team_id": 3,
        "judge_id": 2,
        "judge_role": "panellist",
        "is_taken": True,
        "score": 8,
        "comments": "Explained the call clearly.",
    }
    from_chair = {
        "debate_id": 1,
        "round_id": 1,
        "giver_id": 1,
        "giver_role": "chair",
        "judge_id": 2,
        "judge_role": "panellist",
        "is_taken": True,
        "score": 6,
        "comments": "",
    }
    from_trainee = {
        "debate_id": 1,
        "round_id": 1,
        "giver_id": 3,
        "giver_role": "trainee",
        "judge_id": 1,
        "judge_role": "chair",
        "is_taken": True,
        "score": 9,
        "comments": "",
    }
    assert saved.status_code == http.HTTPStatus.CREATED
    assert teams_in_debate == [from_team]
    assert teams_in_round == [from_team]
    assert teams_on_panellist == [from_team]
    assert judges_in_debate == [from_chair, from_trainee]
    assert judges_in_round == [from_chair, from_trainee]
    assert judges_on_chair == [from_trainee]
    assert given_by_chair == [from_chair]


def test_feedback_in_a_round_follows_the_tournaments_list_of_rooms() -> None:
    """Debate 1 moves to the last room, whose name comes before that of debate 2's."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "manchesteriv"},
        )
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
            client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
        for room in ("Room 3.204", "Room 5.211", "Room 4.209"):
            client.post("/api/v1/rooms", json={"name": room, "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        client.patch(
            "/api/v1/rounds/1/draw/rooms",
            json={"moves": [{"debate_id": 1, "room_id": 3}]},
        ).raise_for_status()
        seats = []
        for judge_id, (name, role, debate_id) in enumerate(
            (
                ("Emmeline Pankhurst", "chair", 1),
                ("Dorothy Hodgkin", "panellist", 1),
                ("Rosalind Franklin", "chair", 2),
                ("Ivana Horvat", "panellist", 2),
            ),
            start=1,
        ):
            client.post(
                "/api/v1/judges",
                json={
                    "name": name,
                    "tournament_id": 1,
                    "institution_id": None,
                    "highest_role": role,
                    "base_score": 5,
                },
            )
            seats.append(
                {
                    "judge_id": judge_id,
                    "origin": {"type": "unplaced"},
                    "destination": {
                        "type": "seat",
                        "debate_id": debate_id,
                        "role": role,
                    },
                },
            )
        client.patch("/api/v1/rounds/1/draw/judges", json={"moves": seats})
        client.put("/api/v1/debates/1/feedback-from-judges/2/1", json={"score": 5})
        client.put("/api/v1/debates/2/feedback-from-judges/4/3", json={"score": 5})
        team_ids = client.get("/api/v1/debates/1").json()["team_ids"]
        team_id = team_ids["opening_government"]
        client.put(
            f"/api/v1/debates/1/feedback-from-teams/{team_id}/1",
            json={"score": 5},
        )
        other_team_ids = client.get("/api/v1/debates/2").json()["team_ids"]
        other_team_id = other_team_ids["opening_government"]
        client.put(
            f"/api/v1/debates/2/feedback-from-teams/{other_team_id}/3",
            json={"score": 5},
        )
        from_judges = client.get("/api/v1/rounds/1/feedback-from-judges").json()
        from_teams = client.get("/api/v1/rounds/1/feedback-from-teams").json()

    assert [piece["debate_id"] for piece in from_judges] == [2, 1]
    assert [piece["debate_id"] for piece in from_teams] == [2, 1]


def test_feedback_across_rounds_is_in_the_order_that_the_rounds_are_held() -> None:
    """The feedback for round 2 comes in before the feedback for round 1."""
    with http_client() as client:
        _draw_debate(client)
        _save_ballot(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/2/draw").raise_for_status()
        client.patch(
            "/api/v1/rounds/2/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 1,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 2,
                            "role": "chair",
                        },
                    },
                    {
                        "judge_id": 2,
                        "origin": {"type": "unplaced"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 2,
                            "role": "panellist",
                        },
                    },
                ],
            },
        ).raise_for_status()
        client.put("/api/v1/debates/2/feedback-from-judges/2/1", json={"score": 3})
        client.put("/api/v1/debates/2/feedback-from-teams/1/1", json={"score": 4})
        client.put("/api/v1/debates/1/feedback-from-judges/2/1", json={"score": 7})
        client.put("/api/v1/debates/1/feedback-from-teams/1/1", json={"score": 8})
        from_teams = client.get("/api/v1/judges/1/feedback-from-teams").json()
        from_judges = client.get("/api/v1/judges/1/feedback-from-judges").json()
        given_by_panellist = client.get("/api/v1/judges/2/feedback-given").json()
        scores = client.get("/api/v1/tournaments/1/feedback-scores").json()

    assert [piece["round_id"] for piece in from_teams] == [1, 2]
    assert [piece["round_id"] for piece in from_judges] == [1, 2]
    assert [piece["round_id"] for piece in given_by_panellist] == [1, 2]
    assert scores == [
        {"judge_id": 1, "from_teams": [8, 4], "from_judges": [7, 3]},
        {"judge_id": 2, "from_teams": [], "from_judges": []},
        {"judge_id": 3, "from_teams": [], "from_judges": []},
    ]


def test_team_can_give_feedback_on_each_judge_who_delivered_the_adjudication() -> None:
    """The chair and the panellist both contributed to the adjudication."""
    with http_client() as client:
        _draw_debate(client)
        client.put("/api/v1/debates/1/feedback-from-teams/2/1", json={"score": 4})
        client.put("/api/v1/debates/1/feedback-from-teams/2/2", json={"score": 7})
        saved = client.get("/api/v1/debates/1/feedback-from-teams").json()

    assert [(piece["judge_id"], piece["score"]) for piece in saved] == [(1, 4), (2, 7)]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/debates/1/feedback-from-teams/2/1", id="from-team"),
        pytest.param("/api/v1/debates/1/feedback-from-judges/2/1", id="from-judge"),
    ],
)
def test_second_piece_from_a_giver_on_a_judge_replaces_the_first(url: str) -> None:
    """A giver has one piece of feedback on a judge of their debate."""
    with http_client() as client:
        _draw_debate(client)
        first = client.put(url, json={"score": 4, "comments": "Missed our extension."})
        second = client.put(url, json={"score": 7})
        saved = client.get(url).json()

    assert first.status_code == http.HTTPStatus.CREATED
    assert second.status_code == http.HTTPStatus.NO_CONTENT
    assert (saved["score"], saved["comments"]) == (7, "")


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/debates/1/feedback-from-teams/1/3", id="team-on-trainee"),
        pytest.param(
            "/api/v1/debates/1/feedback-from-judges/2/3",
            id="panellist-on-trainee",
        ),
        pytest.param(
            "/api/v1/debates/1/feedback-from-judges/1/1",
            id="judge-on-themselves",
        ),
    ],
)
def test_feedback_that_the_tournament_does_not_take_is_refused(url: str) -> None:
    """WUDC takes none from a wing on a wing. Nobody takes the other two."""
    with http_client() as client:
        _draw_debate(client)
        response = client.put(url, json={"score": 5})
        saved = client.get(url)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/feedback-not-taken"
    assert saved.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    ("url", "detail"),
    [
        pytest.param(
            "/api/v1/debates/2/feedback-from-teams/1/1",
            "Debate not found.",
            id="from-team-in-no-debate",
        ),
        pytest.param(
            "/api/v1/debates/2/feedback-from-judges/1/2",
            "Debate not found.",
            id="from-judge-in-no-debate",
        ),
        pytest.param(
            "/api/v1/debates/1/feedback-from-teams/5/1",
            "Team not found.",
            id="from-team-elsewhere",
        ),
        pytest.param(
            "/api/v1/debates/1/feedback-from-teams/1/4",
            "Judge not found.",
            id="from-team-on-judge-elsewhere",
        ),
        pytest.param(
            "/api/v1/debates/1/feedback-from-judges/4/1",
            "Giver not found.",
            id="from-judge-elsewhere",
        ),
        pytest.param(
            "/api/v1/debates/1/feedback-from-judges/1/4",
            "Judge not found.",
            id="on-judge-elsewhere",
        ),
    ],
)
def test_feedback_is_only_from_and_on_those_in_the_debate(
    url: str,
    detail: str,
) -> None:
    """Team 5 and judge 4 are in the tournament, but not in debate 1."""
    with http_client() as client:
        _draw_debate(client)
        client.post("/api/v1/teams", json={"name": "Manchester B", "tournament_id": 1})
        client.post(
            "/api/v1/judges",
            json={
                "name": "Ivana Horvat",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 5,
            },
        )
        response = client.put(url, json={"score": 5})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/debates/1/feedback-from-teams/1/1", id="from-team"),
        pytest.param("/api/v1/debates/1/feedback-from-judges/2/1", id="from-judge"),
    ],
)
def test_feedback_is_read_where_it_was_saved_until_it_is_deleted(url: str) -> None:
    """Feedback can be deleted once."""
    with http_client() as client:
        _draw_debate(client)
        client.put(url, json={"score": 5, "comments": "Fair."})
        saved = client.get(url).json()
        deleted = client.delete(url)
        gone = client.get(url)
        repeated = client.delete(url)

    assert (saved["judge_id"], saved["score"], saved["comments"]) == (1, 5, "Fair.")
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert gone.status_code == http.HTTPStatus.NOT_FOUND
    assert repeated.status_code == http.HTTPStatus.NOT_FOUND


def test_debate_lists_who_can_give_feedback_on_whom() -> None:
    """Teams give it on the chair or the panellist, who have a vote."""
    with http_client() as client:
        _draw_debate(client)
        paths = client.get("/api/v1/debates/1/feedback-paths").json()

    assert paths == [
        {"type": "team", "team_id": 1, "judge_id": 1},
        {"type": "team", "team_id": 1, "judge_id": 2},
        {"type": "team", "team_id": 2, "judge_id": 1},
        {"type": "team", "team_id": 2, "judge_id": 2},
        {"type": "team", "team_id": 3, "judge_id": 1},
        {"type": "team", "team_id": 3, "judge_id": 2},
        {"type": "team", "team_id": 4, "judge_id": 1},
        {"type": "team", "team_id": 4, "judge_id": 2},
        {"type": "judge", "giver_id": 1, "judge_id": 2},
        {"type": "judge", "giver_id": 1, "judge_id": 3},
        {"type": "judge", "giver_id": 2, "judge_id": 1},
        {"type": "judge", "giver_id": 3, "judge_id": 1},
    ]


def test_feedback_is_owed_from_the_ballot_until_it_is_given() -> None:
    """Team 1 gives its piece on the panellist, and the trainee theirs on the chair."""
    with http_client() as client:
        _draw_debate(client)
        before_ballot = client.get("/api/v1/rounds/1/missing-feedback").json()
        _save_ballot(client)
        client.put("/api/v1/debates/1/feedback-from-teams/1/2", json={"score": 5})
        client.put("/api/v1/debates/1/feedback-from-judges/3/1", json={"score": 5})
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert before_ballot == []
    assert missing == [
        {"type": "team", "debate_id": 1, "team_id": 2},
        {"type": "team", "debate_id": 1, "team_id": 3},
        {"type": "team", "debate_id": 1, "team_id": 4},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 2},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 3},
        {"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 1},
    ]


def test_teams_give_no_feedback_in_a_closed_round() -> None:
    """Teams hear no adjudication in a closed round, so only the judges owe feedback.

    Imperial A gave its feedback before the round was closed.
    """
    with http_client() as client:
        _draw_debate(client)
        _save_ballot(client)
        client.put("/api/v1/debates/1/feedback-from-teams/2/1", json={"score": 5})
        closed = client.patch("/api/v1/rounds/1", json={"adjudication": "closed"})
        given_before = client.get("/api/v1/debates/1/feedback-from-teams/2/1").json()
        from_team = client.put(
            "/api/v1/debates/1/feedback-from-teams/1/1",
            json={"score": 5},
        )
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert closed.json()["adjudication"] == "closed"
    assert given_before["is_taken"] is False
    assert from_team.status_code == http.HTTPStatus.CONFLICT
    assert from_team.json()["type"] == "/problems/feedback-not-taken"
    assert missing == [
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 2},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 3},
        {"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 1},
        {"type": "judge", "debate_id": 1, "giver_id": 3, "judge_id": 1},
    ]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/debates/1/feedback-from-teams/1/2", id="team-on-them"),
        pytest.param("/api/v1/debates/1/feedback-from-judges/1/2", id="judge-on-them"),
        pytest.param("/api/v1/debates/1/feedback-from-judges/2/1", id="from-them"),
    ],
)
def test_judge_with_feedback_in_a_debate_cannot_leave_it(url: str) -> None:
    """The panellist stays on the debate, and so does the feedback."""
    with http_client() as client:
        _draw_debate(client)
        client.put(url, json={"score": 5})
        response = client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 2,
                        "origin": {"type": "seat", "debate_id": 1, "role": "panellist"},
                        "destination": {"type": "unplaced"},
                    },
                ],
            },
        )
        saved = client.get(url)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-have-feedback"
    assert response.json()["judge_ids"] == [2]
    assert saved.status_code == http.HTTPStatus.OK


def test_feedback_that_is_no_longer_taken_is_kept_and_counts_for_nothing() -> None:
    """The panellist became a trainee after Manchester A gave feedback on them."""
    with http_client() as client:
        _draw_debate(client)
        _save_ballot(client)
        client.put("/api/v1/debates/1/feedback-from-teams/1/2", json={"score": 5})
        client.patch(
            "/api/v1/rounds/1/draw/judges",
            json={
                "moves": [
                    {
                        "judge_id": 2,
                        "origin": {"type": "seat", "debate_id": 1, "role": "panellist"},
                        "destination": {
                            "type": "seat",
                            "debate_id": 1,
                            "role": "trainee",
                        },
                    },
                ],
            },
        ).raise_for_status()
        kept = client.get("/api/v1/debates/1/feedback-from-teams").json()
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()
        scores = client.get("/api/v1/tournaments/1/feedback-scores").json()

    assert [
        (piece["team_id"], piece["judge_role"], piece["is_taken"]) for piece in kept
    ] == [(1, "trainee", False)]
    assert scores[1] == {"judge_id": 2, "from_teams": [], "from_judges": []}
    assert missing == [
        {"type": "team", "debate_id": 1, "team_id": 1},
        {"type": "team", "debate_id": 1, "team_id": 2},
        {"type": "team", "debate_id": 1, "team_id": 3},
        {"type": "team", "debate_id": 1, "team_id": 4},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 2},
        {"type": "judge", "debate_id": 1, "giver_id": 1, "judge_id": 3},
        {"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 1},
        {"type": "judge", "debate_id": 1, "giver_id": 3, "judge_id": 1},
    ]


def test_tournament_starts_with_the_wudc_expectations() -> None:
    """Teams owe feedback, and so do the chair and each wing on each other."""
    with http_client() as client:
        client.post("/api/v1/tournaments", json={"name": "Manchester IV", "slug": "iv"})
        expectations = client.get(
            "/api/v1/tournaments/1/feedback-expectations",
        ).json()

    assert expectations == {
        "from_teams": "expected",
        "chair_on_panellist": "expected",
        "chair_on_trainee": "expected",
        "panellist_on_chair": "expected",
        "panellist_on_panellist": "not_taken",
        "panellist_on_trainee": "not_taken",
        "trainee_on_chair": "expected",
        "trainee_on_panellist": "not_taken",
        "trainee_on_trainee": "not_taken",
    }


def test_changed_expectations_change_what_is_taken_and_owed() -> None:
    """Teams stop giving feedback, wings can, and panellists owe it on trainees."""
    with http_client() as client:
        _draw_debate(client)
        _save_ballot(client)
        expectations = {
            "from_teams": "not_taken",
            "chair_on_panellist": "not_taken",
            "chair_on_trainee": "not_taken",
            "panellist_on_chair": "not_taken",
            "panellist_on_panellist": "accepted",
            "panellist_on_trainee": "expected",
            "trainee_on_chair": "not_taken",
            "trainee_on_panellist": "accepted",
            "trainee_on_trainee": "not_taken",
        }
        changed = client.put(
            "/api/v1/tournaments/1/feedback-expectations",
            json=expectations,
        )
        saved = client.get("/api/v1/tournaments/1/feedback-expectations").json()
        from_team = client.put(
            "/api/v1/debates/1/feedback-from-teams/1/1",
            json={"score": 5},
        )
        from_trainee = client.put(
            "/api/v1/debates/1/feedback-from-judges/3/2",
            json={"score": 5},
        )
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert changed.status_code == http.HTTPStatus.NO_CONTENT
    assert saved == expectations
    assert from_team.status_code == http.HTTPStatus.CONFLICT
    assert from_trainee.status_code == http.HTTPStatus.CREATED
    assert missing == [{"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 3}]


def test_feedback_stops_counting_when_the_tournament_stops_taking_it() -> None:
    """The chair gave feedback on the panellist while the tournament took it."""
    with http_client() as client:
        _draw_debate(client)
        client.put("/api/v1/debates/1/feedback-from-judges/1/2", json={"score": 5})
        client.put(
            "/api/v1/tournaments/1/feedback-expectations",
            json={
                "from_teams": "expected",
                "chair_on_panellist": "not_taken",
                "chair_on_trainee": "expected",
                "panellist_on_chair": "expected",
                "panellist_on_panellist": "not_taken",
                "panellist_on_trainee": "not_taken",
                "trainee_on_chair": "expected",
                "trainee_on_panellist": "not_taken",
                "trainee_on_trainee": "not_taken",
            },
        )
        kept = client.get("/api/v1/debates/1/feedback-from-judges/1/2").json()
        scores = client.get("/api/v1/tournaments/1/feedback-scores").json()

    assert kept["is_taken"] is False
    assert scores[1] == {"judge_id": 2, "from_teams": [], "from_judges": []}


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/tournaments/1/feedback-expectations", id="expectations"),
        pytest.param("/api/v1/tournaments/1/feedback-scores", id="scores"),
        pytest.param("/api/v1/debates/1/feedback-paths", id="paths-in-debate"),
        pytest.param("/api/v1/debates/1/feedback-from-teams", id="teams-in-debate"),
        pytest.param("/api/v1/debates/1/feedback-from-judges", id="judges-in-debate"),
        pytest.param("/api/v1/rounds/1/feedback-from-teams", id="teams-in-round"),
        pytest.param("/api/v1/rounds/1/feedback-from-judges", id="judges-in-round"),
        pytest.param("/api/v1/rounds/1/missing-feedback", id="missing-in-round"),
        pytest.param("/api/v1/judges/1/feedback-from-teams", id="teams-on-judge"),
        pytest.param("/api/v1/judges/1/feedback-from-judges", id="judges-on-judge"),
        pytest.param("/api/v1/judges/1/feedback-given", id="given-by-judge"),
    ],
)
def test_feedback_of_what_does_not_exist_is_not_found(url: str) -> None:
    """Nothing has been added, so there is no tournament, debate, round, or judge."""
    with http_client() as client:
        response = client.get(url)

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_expectations_are_not_saved_for_a_tournament_that_does_not_exist() -> None:
    """Nothing has been added, so there is no tournament 1."""
    with http_client() as client:
        response = client.put(
            "/api/v1/tournaments/1/feedback-expectations",
            json={
                "from_teams": "expected",
                "chair_on_panellist": "expected",
                "chair_on_trainee": "expected",
                "panellist_on_chair": "expected",
                "panellist_on_panellist": "expected",
                "panellist_on_trainee": "expected",
                "trainee_on_chair": "expected",
                "trainee_on_panellist": "expected",
                "trainee_on_trainee": "expected",
            },
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
