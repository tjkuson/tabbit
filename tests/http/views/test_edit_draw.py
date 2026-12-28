import html
import http
import json

import httpx2
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_debate(client: TestClient) -> None:
    """Draw debate 1 between Manchester and Zagreb, then add swing team 3."""
    client.post(
        "/",
        data={
            "name": "Manchester Schools",
            "slug": "schools",
            "format": "wsdc",
            "rounds": 1,
        },
    )
    for name in ("Manchester", "Zagreb"):
        _add_team(client, name)
    client.post("/tournaments/schools/rooms", data={"names": "Room 3.204"})
    client.post(
        "/tournaments/schools/regulations",
        data={"draw_method": "round_by_round", "ballot_count": "every_ballot"},
    ).raise_for_status()
    client.post("/tournaments/schools/rounds/1/draw").raise_for_status()
    _add_team(client, "Swing")
    client.post(
        "/tournaments/schools/teams/3/kind",
        data={"kind": "swing"},
    ).raise_for_status()


def _add_team(client: TestClient, name: str) -> None:
    client.post(
        "/tournaments/schools/teams",
        data={
            "name": name,
            "speaker_names": ["Alan Turing", "Ada Lovelace", "Mary Somerville"],
            "institution_ids": ["none", "none", "none"],
        },
    ).raise_for_status()


def _get_teams(client: TestClient) -> dict[str, int]:
    debate = client.get("/api/v1/debates/1").json()
    return dict(debate["team_ids"])


def _edit(
    client: TestClient,
    *team_ids: int,
    debate_id: int = 1,
    revision: int = 0,
) -> httpx2.Response:
    """Save a page that was opened at a revision of the debate, with these teams."""
    return client.post(
        "/tournaments/schools/rounds/1/draw/teams",
        data={
            "debates": json.dumps({"debate_id": debate_id, "revision": revision}),
            "team_ids": team_ids,
        },
    )


def test_swing_team_is_put_into_the_draw_by_hand() -> None:
    """The page starts from the draw, and offers the teams that are not in it."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
        round_page = client.get("/tournaments/schools/rounds/1")
        page = client.get("/tournaments/schools/rounds/1/draw/teams")
        saved = _edit(client, 3, drawn["opposition"])
        edited = _get_teams(client)

    assert "Edit the draw by hand</a>" in round_page.text
    assert f'value="{drawn["proposition"]}" selected' in page.text
    assert f'value="{drawn["opposition"]}" selected' in page.text
    assert page.text.count("Swing (swing team)</option>") == 2
    assert "draw the round again" in page.text
    assert saved.url.path == "/tournaments/schools/rounds/1"
    assert edited == {"proposition": 3, "opposition": drawn["opposition"]}


def test_old_page_does_not_undo_an_edit_made_since() -> None:
    """The page shows the draw as it is now, without the choices that were refused."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
        _edit(client, 3, drawn["opposition"]).raise_for_status()
        refused = _edit(client, drawn["opposition"], drawn["proposition"])

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "The draw changed after you opened the page" in refused.text
    assert '{"debate_id":1,"revision":1}' in html.unescape(refused.text)
    assert 'value="3" selected' in refused.text
    assert f'value="{drawn["proposition"]}" selected' not in refused.text


def test_team_chosen_twice_is_named_and_the_choices_are_kept() -> None:
    """Manchester is on both sides, which is easy to do halfway through a swap."""
    with http_client() as client:
        _draw_debate(client)
        refused = _edit(client, 1, 1)

    assert refused.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Check Manchester." in refused.text
    assert refused.text.count('value="1" selected') == 2


def test_round_without_a_draw_has_none_to_edit() -> None:
    """The page is only for debates that have been drawn."""
    with http_client() as client:
        _draw_debate(client)
        client.post(
            "/tournaments/schools/rounds/1/draw/delete",
            data={"debates": '{"debate_id": 1, "revision": 0}'},
        )
        response = client.get("/tournaments/schools/rounds/1/draw/teams")

    assert response.status_code == http.HTTPStatus.NOT_FOUND


def test_deleted_team_is_still_listed_as_a_change_to_announce() -> None:
    """People were told that it was in the debate, so they need to hear who is now."""
    with http_client() as client:
        _draw_debate(client)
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
        leaving = debate["team_ids"]["proposition"]
        _edit(client, 3, debate["team_ids"]["opposition"]).raise_for_status()
        client.delete(f"/api/v1/teams/{leaving}").raise_for_status()
        page = client.get("/tournaments/schools/rounds/1")

    assert "Changes to announce" in page.text
    assert "Deleted team" in page.text


def test_debate_that_is_back_on_is_listed_as_not_announced() -> None:
    """The debate was a forfeit when the draw was announced, so it is new to people."""
    with http_client() as client:
        _draw_debate(client)
        client.put("/api/v1/teams/1/withdrawal", json={"round_id": 1})
        client.put("/api/v1/rounds/1/draw/announcement", json={"debates": []})
        client.delete("/api/v1/teams/1/withdrawal").raise_for_status()
        page = client.get("/tournaments/schools/rounds/1")

    _, to_announce = page.text.split("Changes to announce")
    assert "<td>Not announced</td>" in to_announce
    assert "Room 3.204" in to_announce


def test_old_page_cannot_delete_a_draw_that_was_edited_since() -> None:
    """It is the same debate, with teams that the director has not seen."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
        _edit(client, drawn["proposition"], 3).raise_for_status()
        refused = client.post(
            "/tournaments/schools/rounds/1/draw/delete",
            data={"debates": '{"debate_id": 1, "revision": 0}'},
        )
        debates = client.get("/api/v1/debates", params={"tournament_id": 1}).json()

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Nothing was deleted" in refused.text
    assert len(debates) == 1


def test_page_for_a_draw_that_was_deleted_does_not_change_the_new_one() -> None:
    """The new draw's debate is debate 2."""
    with http_client() as client:
        _draw_debate(client)
        client.delete("/api/v1/rounds/1/draw").raise_for_status()
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"teams": [{"team_id": 3, "is_available": False}]},
        ).raise_for_status()
        client.post("/api/v1/rounds/1/draw").raise_for_status()
        refused = _edit(client, 3, 1)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "The draw changed after you opened the page" in refused.text
    assert '{"debate_id":2,"revision":0}' in html.unescape(refused.text)


def test_team_that_withdrew_has_to_be_chosen_again() -> None:
    """The swing team is not offered any more, so nothing is chosen in its place."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
        client.put("/api/v1/teams/3/withdrawal", json={"round_id": 1})
        refused = _edit(client, drawn["proposition"], 3)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "A team withdrew after you opened the page." in refused.text
    assert refused.text.count(" selected") == 1


def test_debate_with_feedback_is_only_offered_its_own_teams() -> None:
    """A page from before the feedback is told why."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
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
        client.post(
            "/api/v1/feedback",
            json={
                "debate_id": 1,
                "giver": {"type": "team", "team_id": 1},
                "judge_id": 1,
                "score": 5,
            },
        ).raise_for_status()
        page = client.get("/tournaments/schools/rounds/1/draw/teams")
        refused = _edit(client, drawn["proposition"], 3)

    assert "Swing" not in page.text
    assert "draw the round again" not in page.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "A debate that has a result or feedback keeps its teams." in refused.text


def test_forfeited_debate_needs_a_room_to_go_ahead() -> None:
    """Its room was made unavailable once nobody was going to debate there."""
    with http_client() as client:
        _draw_debate(client)
        drawn = _get_teams(client)
        client.put(
            f"/api/v1/teams/{drawn['opposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        client.patch(
            "/api/v1/rounds/1/availability",
            json={"rooms": [{"room_id": 1, "is_available": False}]},
        ).raise_for_status()
        refused = _edit(client, drawn["proposition"], 3, revision=1)
        after = _get_teams(client)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "1 more must be available first." in refused.text
    assert after == drawn


def test_every_position_needs_a_team() -> None:
    """The page asks for them all, so it does not send anything else."""
    with http_client() as client:
        _draw_debate(client)
        response = _edit(client, 1)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


def test_teams_stay_once_the_final_is_drawn() -> None:
    """Manchester or Zagreb reached it by a forfeit, with Imperial, who joined late."""
    with http_client() as client:
        _draw_debate(client)
        _add_team(client, "Imperial")
        drawn = _get_teams(client)
        client.put(
            f"/api/v1/teams/{drawn['opposition']}/withdrawal",
            json={"round_id": 1},
        ).raise_for_status()
        client.post(
            "/tournaments/schools/breaks",
            data={
                "name": "Open",
                "sequence": 1,
                "size": 2,
                "multiple_breaks": "forbidden",
                "eligible_teams": "every_team",
            },
        ).raise_for_status()
        client.post(
            "/tournaments/schools/breaks/1/break",
            data={"choice": f'{{"team_ids": [{drawn["proposition"]}, 4], "ties": []}}'},
        ).raise_for_status()
        client.post(
            "/tournaments/schools/rounds/elimination",
            data={"sequence": 1, "name": "Final"},
        ).raise_for_status()
        client.post("/tournaments/schools/breaks/1/rounds", data={"round_ids": 2})
        client.post("/tournaments/schools/rounds/2/draw").raise_for_status()
        refused = _edit(client, drawn["proposition"], 3, revision=1)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "An elimination round has been drawn" in refused.text
    assert "Swing" not in refused.text
