import http

import httpx2
import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_debate(client: TestClient) -> None:
    """Draw round 1's one debate, with judges 1 to 3 as chair, panellist, and trainee.

    Each team has one speaker, who has their team's ID.
    """
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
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


def _save_result(client: TestClient) -> None:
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
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [*points],
            "speeches": speeches,
        },
    ).raise_for_status()


def _give_feedback(
    client: TestClient,
    *,
    debate_id: int = 1,
    giver: dict[str, str | int],
    judge_id: int,
    score: int = 5,
) -> httpx2.Response:
    return client.post(
        "/api/v1/feedback",
        json={
            "debate_id": debate_id,
            "giver": giver,
            "judge_id": judge_id,
            "score": score,
        },
    )


@pytest.mark.parametrize(
    ("filters", "feedback_ids"),
    [
        pytest.param({"tournament_id": 1}, [1, 2, 3], id="tournament"),
        pytest.param({"tournament_id": 1, "judge_id": 2}, [1, 2], id="on-judge"),
        pytest.param({"tournament_id": 1, "from_team_id": 3}, [1], id="from-team"),
        pytest.param({"tournament_id": 1, "from_judge_id": 3}, [3], id="from-judge"),
        pytest.param({"tournament_id": 2}, [], id="other-tournament"),
    ],
)
def test_feedback_is_listed_by_who_gave_it_and_whom_it_is_on(
    filters: dict[str, int],
    feedback_ids: list[int],
) -> None:
    """A team and the chair give it on the panellist, and the trainee on the chair."""
    with http_client() as client:
        _draw_debate(client)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "zg",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        _give_feedback(client, giver={"type": "team", "team_id": 3}, judge_id=2)
        _give_feedback(client, giver={"type": "judge", "judge_id": 1}, judge_id=2)
        _give_feedback(client, giver={"type": "judge", "judge_id": 3}, judge_id=1)
        listed = client.get("/api/v1/feedback", params=filters).json()

    assert [piece["id"] for piece in listed] == feedback_ids


def test_feedback_in_a_round_follows_the_tournaments_list_of_rooms() -> None:
    """Debate 1 moves to the last room, whose name comes before that of debate 2's."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "manchesteriv",
                "regulations": {"format": "british_parliamentary"},
            },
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
        panellist = {"type": "judge", "judge_id": 2}
        other_panellist = {"type": "judge", "judge_id": 4}
        _give_feedback(client, debate_id=1, giver=panellist, judge_id=1)
        _give_feedback(client, debate_id=2, giver=other_panellist, judge_id=3)
        listed = client.get(
            "/api/v1/feedback",
            params={"tournament_id": 1, "round_id": 1},
        ).json()

    assert [piece["debate_id"] for piece in listed] == [2, 1]


def test_feedback_across_rounds_is_in_the_order_that_the_rounds_are_held() -> None:
    """The feedback for round 2 comes in before the feedback for round 1."""
    with http_client() as client:
        _draw_debate(client)
        _save_result(client)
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
        panellist = {"type": "judge", "judge_id": 2}
        _give_feedback(client, debate_id=2, giver=panellist, judge_id=1)
        _give_feedback(client, debate_id=1, giver=panellist, judge_id=1)
        every_round = client.get("/api/v1/feedback", params={"tournament_id": 1})
        second_round = client.get(
            "/api/v1/feedback",
            params={"tournament_id": 1, "round_id": 2},
        )
        first_debate = client.get(
            "/api/v1/feedback",
            params={"tournament_id": 1, "debate_id": 1},
        )

    assert [piece["round_id"] for piece in every_round.json()] == [1, 2]
    assert [piece["round_id"] for piece in second_round.json()] == [2]
    assert [piece["debate_id"] for piece in first_debate.json()] == [1]


def test_team_can_give_feedback_on_each_judge_who_delivered_the_adjudication() -> None:
    """The chair and the panellist both contributed to the adjudication."""
    with http_client() as client:
        _draw_debate(client)
        team = {"type": "team", "team_id": 2}
        on_chair = _give_feedback(client, giver=team, judge_id=1)
        on_panellist = _give_feedback(client, giver=team, judge_id=2)

    assert on_chair.status_code == http.HTTPStatus.CREATED
    assert on_panellist.status_code == http.HTTPStatus.CREATED


@pytest.mark.parametrize(
    "giver",
    [
        pytest.param({"type": "team", "team_id": 2}, id="team"),
        pytest.param({"type": "judge", "judge_id": 2}, id="judge"),
    ],
)
def test_giver_has_one_piece_of_feedback_on_a_judge(
    giver: dict[str, str | int],
) -> None:
    """A second piece is refused, so that it does not replace the first unseen."""
    with http_client() as client:
        _draw_debate(client)
        _give_feedback(client, giver=giver, judge_id=1, score=4)
        repeated = _give_feedback(client, giver=giver, judge_id=1, score=7)
        listed = client.get("/api/v1/feedback", params={"tournament_id": 1}).json()

    assert repeated.status_code == http.HTTPStatus.CONFLICT
    assert repeated.json()["type"] == "/problems/feedback-already-given"
    assert [piece["score"] for piece in listed] == [4]


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"score": 7}, id="score"),
        pytest.param({"comments": "Weighed the closing half well."}, id="comments"),
    ],
)
def test_feedback_can_be_corrected(change: dict[str, str | int]) -> None:
    """What is left out of the correction stays as it was."""
    with http_client() as client:
        _draw_debate(client)
        before = _give_feedback(
            client,
            giver={"type": "team", "team_id": 2},
            judge_id=1,
        ).json()
        corrected = client.patch("/api/v1/feedback/1", json=change)
        saved = client.get("/api/v1/feedback/1").json()

    assert corrected.status_code == http.HTTPStatus.OK
    assert corrected.json() == before | change
    assert saved == before | change


@pytest.mark.parametrize(
    ("giver", "judge_id"),
    [
        pytest.param({"type": "team", "team_id": 1}, 3, id="team-on-trainee"),
        pytest.param({"type": "judge", "judge_id": 2}, 3, id="panellist-on-trainee"),
        pytest.param({"type": "judge", "judge_id": 1}, 1, id="judge-on-themselves"),
    ],
)
def test_feedback_that_the_tournament_does_not_take_is_refused(
    giver: dict[str, str | int],
    judge_id: int,
) -> None:
    """WUDC takes none from a wing on a wing. Nobody takes the other two."""
    with http_client() as client:
        _draw_debate(client)
        response = _give_feedback(client, giver=giver, judge_id=judge_id)
        listed = client.get("/api/v1/feedback", params={"tournament_id": 1}).json()

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/feedback-not-taken"
    assert listed == []


@pytest.mark.parametrize(
    ("debate_id", "giver", "judge_id", "problem"),
    [
        pytest.param(
            2,
            {"type": "team", "team_id": 1},
            1,
            "/problems/debate-not-found",
            id="no-debate",
        ),
        pytest.param(
            1,
            {"type": "team", "team_id": 5},
            1,
            "/problems/giver-not-in-debate",
            id="from-team-elsewhere",
        ),
        pytest.param(
            1,
            {"type": "judge", "judge_id": 4},
            1,
            "/problems/giver-not-in-debate",
            id="from-judge-elsewhere",
        ),
        pytest.param(
            1,
            {"type": "team", "team_id": 1},
            4,
            "/problems/judge-not-on-debate",
            id="on-judge-elsewhere",
        ),
    ],
)
def test_feedback_is_only_from_and_on_those_in_the_debate(
    debate_id: int,
    giver: dict[str, str | int],
    judge_id: int,
    problem: str,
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
        response = _give_feedback(
            client,
            debate_id=debate_id,
            giver=giver,
            judge_id=judge_id,
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


@pytest.mark.parametrize(
    "giver",
    [
        pytest.param({"type": "team", "team_id": 2}, id="team"),
        pytest.param({"type": "judge", "judge_id": 2}, id="judge"),
    ],
)
def test_feedback_is_kept_until_it_is_deleted(giver: dict[str, str | int]) -> None:
    """Feedback can be deleted once."""
    with http_client() as client:
        _draw_debate(client)
        feedback = {
            "debate_id": 1,
            "giver": giver,
            "judge_id": 1,
            "score": 8,
            "comments": "Explained the call clearly.",
        }
        created = client.post("/api/v1/feedback", json=feedback)
        location = created.headers["Location"]
        saved = client.get(location)
        deleted = client.delete(location)
        gone = client.get(location)
        repeated = client.delete(location)

    assert created.status_code == http.HTTPStatus.CREATED
    assert created.json() == {"id": 1, "round_id": 1, "is_taken": True} | feedback
    assert saved.json() == created.json()
    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert gone.status_code == http.HTTPStatus.NOT_FOUND
    assert repeated.status_code == http.HTTPStatus.NOT_FOUND


def test_feedback_is_owed_from_the_result_until_it_is_given() -> None:
    """Team 1 gives its piece on the panellist, and the trainee theirs on the chair."""
    with http_client() as client:
        _draw_debate(client)
        before_result = client.get("/api/v1/rounds/1/missing-feedback").json()
        _save_result(client)
        _give_feedback(client, giver={"type": "team", "team_id": 1}, judge_id=2)
        _give_feedback(client, giver={"type": "judge", "judge_id": 3}, judge_id=1)
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert before_result == []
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
        _save_result(client)
        _give_feedback(client, giver={"type": "team", "team_id": 2}, judge_id=1)
        closed = client.patch("/api/v1/rounds/1", json={"adjudication": "closed"})
        given_before = client.get("/api/v1/feedback/1").json()
        from_team = _give_feedback(
            client,
            giver={"type": "team", "team_id": 1},
            judge_id=1,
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
    ("giver", "judge_id"),
    [
        pytest.param({"type": "team", "team_id": 1}, 2, id="team-on-them"),
        pytest.param({"type": "judge", "judge_id": 1}, 2, id="judge-on-them"),
        pytest.param({"type": "judge", "judge_id": 2}, 1, id="from-them"),
    ],
)
def test_judge_with_feedback_in_a_debate_cannot_leave_it(
    giver: dict[str, str | int],
    judge_id: int,
) -> None:
    """The panellist stays on the debate, and so does the feedback."""
    with http_client() as client:
        _draw_debate(client)
        _give_feedback(client, giver=giver, judge_id=judge_id)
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
        saved = client.get("/api/v1/feedback/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/judges-have-feedback"
    assert response.json()["judge_ids"] == [2]
    assert saved.status_code == http.HTTPStatus.OK


def test_feedback_that_is_no_longer_taken_is_kept_and_is_owed_again() -> None:
    """The panellist became a trainee after Manchester A gave feedback on them."""
    with http_client() as client:
        _draw_debate(client)
        _save_result(client)
        _give_feedback(client, giver={"type": "team", "team_id": 1}, judge_id=2)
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
        kept = client.get("/api/v1/feedback/1").json()
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert kept["is_taken"] is False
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


def test_british_parliamentary_starts_with_the_wudc_expectations() -> None:
    """Teams owe feedback, and so do the chair and each wing on each other."""
    with http_client() as client:
        tournament = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        ).json()

    assert tournament["feedback_expectations"] == {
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


def test_wsdc_trainees_owe_no_feedback_at_first() -> None:
    """They only watch. Everyone else starts as in British Parliamentary."""
    with http_client() as client:
        tournament = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {"format": "wsdc"},
            },
        ).json()

    expectations = tournament["feedback_expectations"]
    assert expectations["trainee_on_chair"] == "not_taken"
    assert expectations["panellist_on_chair"] == "expected"


def test_changed_expectations_change_what_is_taken_and_owed() -> None:
    """Teams stop giving feedback, wings can, and panellists owe it on trainees."""
    with http_client() as client:
        _draw_debate(client)
        _save_result(client)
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
        changed = client.patch(
            "/api/v1/tournaments/1",
            json={"feedback_expectations": expectations},
        )
        from_team = _give_feedback(
            client,
            giver={"type": "team", "team_id": 1},
            judge_id=1,
        )
        from_trainee = _give_feedback(
            client,
            giver={"type": "judge", "judge_id": 3},
            judge_id=2,
        )
        missing = client.get("/api/v1/rounds/1/missing-feedback").json()

    assert changed.status_code == http.HTTPStatus.OK
    assert changed.json()["feedback_expectations"] == expectations
    assert from_team.status_code == http.HTTPStatus.CONFLICT
    assert from_trainee.status_code == http.HTTPStatus.CREATED
    assert missing == [{"type": "judge", "debate_id": 1, "giver_id": 2, "judge_id": 3}]


def test_feedback_stops_counting_when_the_tournament_stops_taking_it() -> None:
    """The chair gave feedback on the panellist while the tournament took it."""
    with http_client() as client:
        _draw_debate(client)
        _give_feedback(client, giver={"type": "judge", "judge_id": 1}, judge_id=2)
        client.patch(
            "/api/v1/tournaments/1",
            json={
                "feedback_expectations": {
                    "from_teams": "expected",
                    "chair_on_panellist": "not_taken",
                    "chair_on_trainee": "expected",
                    "panellist_on_chair": "expected",
                    "panellist_on_panellist": "not_taken",
                    "panellist_on_trainee": "not_taken",
                    "trainee_on_chair": "expected",
                    "trainee_on_panellist": "not_taken",
                    "trainee_on_trainee": "not_taken",
                }
            },
        )
        kept = client.get("/api/v1/feedback/1").json()

    assert kept["is_taken"] is False


def test_form_can_offer_the_feedback_that_nobody_has_given() -> None:
    """The chair has given theirs on the panellist. Teams give none in a closed round."""
    with http_client() as client:
        _draw_debate(client)
        client.patch("/api/v1/rounds/1", json={"adjudication": "closed"})
        _give_feedback(client, giver={"type": "judge", "judge_id": 1}, judge_id=2)
        possible = client.get("/api/v1/debates/1/possible-feedback").json()

    assert possible == [
        {"giver": {"type": "judge", "judge_id": 1}, "judge_id": 3},
        {"giver": {"type": "judge", "judge_id": 2}, "judge_id": 1},
        {"giver": {"type": "judge", "judge_id": 3}, "judge_id": 1},
    ]


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("/api/v1/rounds/1/missing-feedback", id="round"),
        pytest.param("/api/v1/debates/1/possible-feedback", id="debate"),
    ],
)
def test_nobody_is_asked_for_feedback_on_what_does_not_exist(url: str) -> None:
    """An empty list would look as though everyone had given their feedback."""
    with http_client() as client:
        response = client.get(url)

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_feedback_is_deleted_with_its_tournament() -> None:
    """Feedback only keeps a judge or a team from leaving the debate on their own."""
    with http_client() as client:
        _draw_debate(client)
        _give_feedback(client, giver={"type": "team", "team_id": 1}, judge_id=2)
        response = client.delete("/api/v1/tournaments/1")
        left = client.get("/api/v1/feedback/1")

    assert response.status_code == http.HTTPStatus.NO_CONTENT
    assert left.status_code == http.HTTPStatus.NOT_FOUND
