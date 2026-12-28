import http
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_debates(client: TestClient, *extra_teams: str) -> None:
    """Draw a round in two rooms, with four teams and any extra ones."""
    client.post(
        "/",
        data={
            "name": "Manchester IV",
            "slug": "iv",
            "rounds": 1,
            "format": "british_parliamentary",
        },
    )
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A", *extra_teams):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "speaker_names": ["Alan Turing", "Emmeline Pankhurst"],
                "institution_ids": ["none", "none"],
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
    client.post("/tournaments/iv/rounds/1/draw")


def _fill_in_result(
    client: TestClient,
    debate_id: int = 1,
    *,
    zagreb_speakers: tuple[str, str] = ("7", "8"),
    zagreb_points: tuple[str, str] = ("71", "72"),
    ranking: Sequence[int] = range(1, 9),
    revision: int = 0,
) -> dict[str, int | str]:
    """Fill in a result that ranks the teams in the order that they were added."""
    speeches = {
        1: [("1", "81"), ("2", "78")],
        2: [("3", "76"), ("4", "77")],
        3: [("5", "75"), ("6", "75")],
        4: list(zip(zagreb_speakers, zagreb_points, strict=True)),
        5: [("9", "70"), ("10", "70")],
        6: [("11", "69"), ("12", "69")],
        7: [("13", "68"), ("14", "68")],
        8: [("15", "67"), ("16", "67")],
    }
    result: dict[str, int | str] = {"revision": revision}
    team_ids = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
    ranked = [team_id for team_id in ranking if team_id in team_ids.values()]
    for place, team_id in enumerate(ranked, start=1):
        result[f"places.{team_id}"] = place
    for position, team_id in team_ids.items():
        first, second = speeches[team_id]
        result[f"positions.{position}"] = team_id
        result[f"speeches.{team_id}.first.speaker_id"] = first[0]
        result[f"speeches.{team_id}.first.points"] = first[1]
        result[f"speeches.{team_id}.second.speaker_id"] = second[0]
        result[f"speeches.{team_id}.second.points"] = second[1]
    return result


def test_last_result_finishes_the_round() -> None:
    """A round is finished when its last result is saved, and not before."""
    with http_client() as client:
        _draw_debates(client, "Manchester B", "Imperial B", "Oxford B", "Zagreb B")
        result = _fill_in_result(client, debate_id=1)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        after_first = client.get("/tournaments/iv")
        result = _fill_in_result(client, debate_id=2)
        client.post(
            "/tournaments/iv/debates/2/british-parliamentary-preliminary-result",
            data=result,
        )
        after_last = client.get("/tournaments/iv")

    assert "1 result still to enter" in after_first.text
    assert "Every round so far is finished" in after_last.text


def test_team_page_shows_results() -> None:
    """A team's page has its rank and points in each debate with a result."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        before = client.get("/tournaments/iv/teams/2")
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        after = client.get("/tournaments/iv/teams/2")

    assert "No result yet" in before.text
    assert "2nd" in after.text
    assert "153" in after.text


def test_team_page_lists_its_own_debates() -> None:
    """The other debates in a round are left out."""
    with http_client() as client:
        _draw_debates(client, "Manchester B", "Imperial B", "Oxford B", "Zagreb B")
        response = client.get("/tournaments/iv/teams/1")

    assert response.text.count("No result yet") == 1


def test_round_page_lists_its_own_debates() -> None:
    """The debates of earlier rounds are left out."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        response = client.post("/tournaments/iv/rounds/2/draw")

    assert (
        "/tournaments/iv/debates/2/british-parliamentary-preliminary-result"
        in response.text
    )
    assert (
        "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
        not in response.text
    )


def test_saved_result_opens_for_correction() -> None:
    """The form starts with the places, and each speech's speaker and points in order."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        page = client.get(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
        ).text

    of_manchester = page[page.index('id="places.1"') :]
    assert (
        of_manchester.index('value="1" selected')
        < of_manchester.index('value="81"')
        < of_manchester.index('value="2" selected')
        < of_manchester.index('value="78"')
    )
    assert page.count("selected") == 12
    assert 'name="revision" value="1"' in page


def test_result_is_corrected() -> None:
    """Saving the form again changes the result of the debate."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        correction = _fill_in_result(
            client, zagreb_points=("90", "72"), ranking=[4, 1, 2, 3], revision=1
        )
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=correction,
        )

    assert "Zagreb A: 1st, 162 points" in response.text
    assert "Manchester A: 2nd, 159 points" in response.text


def test_result_saved_elsewhere_is_not_replaced() -> None:
    """A result typed while another was being saved is kept, to send as a correction."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        other = _fill_in_result(
            client, zagreb_points=("90", "72"), ranking=[4, 1, 2, 3]
        )
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=other,
        )
        ranking = client.query(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result/ranking",
            data=other,
        )
        round_page = client.get("/tournaments/iv/rounds/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "its saved result is not the same as yours" in response.text
    assert "<td>4th, 143 points</td>" in response.text
    assert "<td>1st, 162 points</td>" in response.text
    assert "<td>Alan Turing 71, Emmeline Pankhurst 72</td>" in response.text
    assert "<td>Alan Turing 90, Emmeline Pankhurst 72</td>" in response.text
    assert "Replace the saved result</button>" in response.text
    assert "its saved result is not the same as yours" in ranking.text
    assert 'value="90"' in response.text
    assert 'name="revision" value="1"' in response.text
    assert "Zagreb A: 4th, 143 points" in round_page.text


def test_teams_keep_their_points_if_the_draw_is_edited_meanwhile() -> None:
    """The page was opened before a swing team took Manchester A's place."""
    result_page = "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
    with http_client() as client:
        _draw_debates(client)
        old_result = _fill_in_result(client)
        client.post("/api/v1/teams", json={"name": "Swing", "tournament_id": 1})
        drawn = client.get("/api/v1/debates/1").json()["team_ids"]
        edited = {
            position: 5 if team_id == 1 else team_id
            for position, team_id in drawn.items()
        }
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={"debates": [{"debate_id": 1, "revision": 0, "team_ids": edited}]},
        ).raise_for_status()
        refused = client.post(result_page, data=old_result)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Its teams or their positions were changed." in refused.text
    assert "Replace the saved result" not in refused.text
    assert "Swing</legend>" in refused.text
    assert 'value="81"' not in refused.text
    assert 'value="76"' in refused.text


def test_old_page_says_that_an_edited_debate_has_a_result() -> None:
    """Otherwise, saving it again would replace a result that nobody had mentioned."""
    result_page = "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        other = _fill_in_result(
            client, zagreb_points=("90", "72"), ranking=[4, 1, 2, 3]
        )
        client.post(result_page, data=result).raise_for_status()
        drawn = client.get("/api/v1/debates/1").json()["team_ids"]
        edited = drawn | {
            "opening_government": drawn["opening_opposition"],
            "opening_opposition": drawn["opening_government"],
        }
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={"debates": [{"debate_id": 1, "revision": 1, "team_ids": edited}]},
        ).raise_for_status()
        refused = client.post(result_page, data=other)

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Its teams or their positions were changed." in refused.text
    assert "Replace the saved result</button>" in refused.text


def test_sending_a_result_twice_saves_it_once() -> None:
    """Pressing the button twice leads to the round, not to a warning."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        saved = client.get("/api/v1/debates/1/result")

    assert response.url.path == "/tournaments/iv/rounds/1"
    assert saved.json()["revision"] == 1


def test_saved_result_counts_in_the_standings() -> None:
    """The winner is at the top, with its rank, team points, and speaker points."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        page = client.get("/tournaments/iv/team-standings").text

    assert (
        page.index(">1<")
        < page.index("Manchester A")
        < page.index(">3<")
        < page.index(">159<")
        < page.index("Imperial A")
    )


def test_standings_warn_about_missing_results() -> None:
    """Standings say that they will change when a round's results are not all in."""
    with http_client() as client:
        _draw_debates(client)
        response = client.get("/tournaments/iv/team-standings")

    assert "is missing 1 result" in response.text


def test_saved_result_counts_in_the_speaker_standings() -> None:
    """The best speaker is ranked first, with points in round 1 and none in round 2."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        page = client.get("/tournaments/iv/speaker-standings")

    text = " ".join(page.text.split())
    assert "Rank by total" in text
    assert (
        '<td>1</td> <th scope="row">Alan Turing</th> '
        '<td><a href="http://testserver/tournaments/iv/teams/1">Manchester A</a></td> '
        '<td><a href="http://testserver/tournaments/iv/debates/1/british-parliamentary-preliminary-result">'
        "81</a></td> <td></td> <td>81</td>"
    ) in text


def test_speaker_standings_can_be_of_a_ticked_tag() -> None:
    """Imperial A's first speaker is fourth in the tournament and alone has the tag."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        client.post("/tournaments/iv/tags", data={"name": "ESL"})
        client.post("/tournaments/iv/tags/1/speakers", data={"speaker_id": 3})
        page = client.get("/tournaments/iv/speaker-standings?tag_ids=1")

    text = " ".join(page.text.split())
    assert "<h1>Speaker standings: ESL</h1>" in text
    assert (
        '<td>1</td> <th scope="row">Alan Turing</th> '
        '<td><a href="http://testserver/tournaments/iv/teams/2">Imperial A</a></td>'
    ) in text
    assert "Manchester A" not in text


def test_ranking_can_be_checked_before_saving() -> None:
    """The form asks for each team's rank and total as it is typed."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        page = client.get(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
        )
        response = client.query(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result/ranking",
            data=result,
        )

    assert (
        "/tournaments/iv/debates/1/british-parliamentary-preliminary-result/ranking"
        in page.text
    )
    assert "Manchester A: 1st, 159 points" in response.text


@pytest.mark.parametrize(
    ("points", "advice"),
    [
        pytest.param("", "Zagreb A, first speaker: no points.", id="missing"),
        pytest.param(
            "49",
            "points are &#34;49&#34;, not a whole number from 50 to 100.",
            id="too low",
        ),
    ],
)
def test_unusable_points_are_refused(points: str, advice: str) -> None:
    """A result with missing or disallowed points is not saved, and says why."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client, zagreb_points=(points, "72"))
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        saved = client.get("/api/v1/debates/1/result")

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "This has not been saved." in response.text
    assert advice in response.text
    assert saved.status_code == http.HTTPStatus.NOT_FOUND


def test_speaker_giving_both_speeches_is_pointed_out() -> None:
    """One speaker can give both speeches, but it is usually a slip."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client, zagreb_speakers=("7", "7"))
        response = client.query(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result/ranking",
            data=result,
        )

    assert response.text.count("one speaker gave both speeches") == 1


def test_refused_result_stays_in_the_form() -> None:
    """A tied result can be corrected without typing it all again."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client, zagreb_points=("74", "76"))
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert 'value="81"' in response.text
    assert response.text.count("selected") == 12


def test_tied_teams_are_named() -> None:
    """Only the teams that are level are named, because their points need checking."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client, zagreb_points=("74", "76"))
        response = client.query(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result/ranking",
            data=result,
        )

    assert "Oxford A" in response.text
    assert "Zagreb A" in response.text
    assert "Manchester A" not in response.text


@pytest.mark.parametrize(
    ("places", "reasons"),
    [
        pytest.param(
            {"places.1": 2, "places.2": 1},
            [
                "Manchester A is second on the ballot, but first by its points.",
                "Imperial A is first on the ballot, but second by its points.",
            ],
            id="another order",
        ),
        pytest.param(
            {"places.1": 2, "places.3": ""},
            [
                "have the same place.",
                "Oxford A has no place.",
            ],
            id="places typed wrongly",
        ),
    ],
)
def test_places_on_the_ballot_are_checked_against_the_points(
    places: dict[str, int | str],
    reasons: list[str],
) -> None:
    """Whoever types the ballot can only slip in one of them without being told."""
    result_page = "/tournaments/iv/debates/1/british-parliamentary-preliminary-result"
    with http_client() as client:
        _draw_debates(client)
        response = client.post(result_page, data=_fill_in_result(client) | places)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    for reason in reasons:
        assert reason in response.text


def test_result_waits_for_speakers() -> None:
    """A team that has lost its speakers is named, with a link to add one."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post("/tournaments/iv/teams/1/speakers/1/delete")
        client.post("/tournaments/iv/teams/1/speakers/2/delete")
        response = client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Add a speaker to Manchester A" in response.text


def test_draw_with_a_result_is_kept() -> None:
    """A draw cannot be deleted once one of its debates has a result."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debates": '{"debate_id": 1, "revision": 0}'},
        )
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Correct result" in response.text


def test_speaker_on_a_result_is_kept() -> None:
    """A speaker who has spoken is kept, even if their page was opened before."""
    with http_client() as client:
        _draw_debates(client)
        result = _fill_in_result(client)
        before = client.get("/tournaments/iv/teams/1")
        client.post(
            "/tournaments/iv/debates/1/british-parliamentary-preliminary-result",
            data=result,
        )
        refused = client.post("/tournaments/iv/teams/1/speakers/1/delete")
        after = client.get("/tournaments/iv/teams/1")

    assert "Delete Alan Turing" in before.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Delete Alan Turing" not in after.text


def test_result_is_only_found_in_its_own_tournament() -> None:
    """A debate has no result under another tournament."""
    with http_client() as client:
        _draw_debates(client)
        client.post(
            "/",
            data={
                "name": "Zagreb Open",
                "slug": "zagrebopen",
                "rounds": 1,
                "format": "british_parliamentary",
            },
        )
        response = client.get(
            "/tournaments/zagrebopen/debates/1/british-parliamentary-preliminary-result"
        )

    assert response.status_code == http.HTTPStatus.NOT_FOUND
