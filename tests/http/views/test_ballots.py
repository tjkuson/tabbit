import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _draw_debates(client: TestClient, *extra_teams: str) -> None:
    """Draw a round in two rooms, with four teams and any extra ones."""
    client.post("/", data={"name": "Manchester IV", "slug": "iv", "rounds": 1})
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A", *extra_teams):
        client.post(
            "/tournaments/iv/teams",
            data={
                "name": team,
                "first_speaker": "Alan Turing",
                "first_institution_id": "none",
                "second_speaker": "Emmeline Pankhurst",
                "second_institution_id": "none",
            },
        )
    client.post("/tournaments/iv/rooms", data={"names": "Simon 3.40\nSimon 3.41"})
    client.post("/tournaments/iv/rounds/1/draw")


def _fill_in_ballot(
    client: TestClient,
    debate_id: int = 1,
    *,
    zagreb_speakers: tuple[str, str] = ("7", "8"),
    zagreb_points: tuple[str, str] = ("71", "72"),
    revision: int = 0,
) -> dict[str, str | tuple[str, str]]:
    """Fill in a ballot that ranks the teams in the order that they were added."""
    speakers = {
        1: ("1", "2"),
        2: ("3", "4"),
        3: ("5", "6"),
        4: zagreb_speakers,
        5: ("9", "10"),
        6: ("11", "12"),
        7: ("13", "14"),
        8: ("15", "16"),
    }
    points = {
        1: ("81", "78"),
        2: ("76", "77"),
        3: ("75", "75"),
        4: zagreb_points,
        5: ("70", "70"),
        6: ("69", "69"),
        7: ("68", "68"),
        8: ("67", "67"),
    }
    ballot: dict[str, str | tuple[str, str]] = {"revision": str(revision)}
    team_ids = client.get(f"/api/v1/debates/{debate_id}").json()["team_ids"]
    for position, team_id in team_ids.items():
        ballot[f"{position}_speakers"] = speakers[team_id]
        ballot[f"{position}_points"] = points[team_id]
    return ballot


def test_last_ballot_finishes_the_round() -> None:
    """A round is finished when its last ballot is saved, and not before."""
    with http_client() as client:
        _draw_debates(client, "Manchester B", "Imperial B", "Oxford B", "Zagreb B")
        ballot = _fill_in_ballot(client, debate_id=1)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        after_first = client.get("/tournaments/iv")
        ballot = _fill_in_ballot(client, debate_id=2)
        client.post("/tournaments/iv/debates/2/preliminary-ballot", data=ballot)
        after_last = client.get("/tournaments/iv")

    assert "1 ballot still to enter" in after_first.text
    assert "Every round so far is finished" in after_last.text


def test_team_page_shows_results() -> None:
    """A team's page has its rank and points in each debate with a ballot."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        before = client.get("/tournaments/iv/teams/2")
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        after = client.get("/tournaments/iv/teams/2")

    assert "No ballot yet" in before.text
    assert "2nd" in after.text
    assert "153" in after.text


def test_team_page_lists_its_own_debates() -> None:
    """The other debates in a round are left out."""
    with http_client() as client:
        _draw_debates(client, "Manchester B", "Imperial B", "Oxford B", "Zagreb B")
        response = client.get("/tournaments/iv/teams/1")

    assert response.text.count("No ballot yet") == 1


def test_round_page_lists_its_own_debates() -> None:
    """The debates of earlier rounds are left out."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        response = client.post("/tournaments/iv/rounds/2/draw")

    assert "/tournaments/iv/debates/2/preliminary-ballot" in response.text
    assert "/tournaments/iv/debates/1/preliminary-ballot" not in response.text


def test_saved_ballot_opens_for_correction() -> None:
    """The form starts with the speaker and points of each speech, in order."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        page = client.get("/tournaments/iv/debates/1/preliminary-ballot").text

    assert (
        page.index('value="1" selected')
        < page.index('value="81"')
        < page.index('value="2" selected')
        < page.index('value="78"')
    )
    assert page.count("selected") == 8
    assert page.count('name="opening_government_speakers"') == 2
    assert page.count('name="opening_government_points"') == 2
    assert 'name="revision" value="1"' in page


def test_ballot_is_corrected() -> None:
    """Saving the form again changes the result of the debate."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        correction = _fill_in_ballot(client, zagreb_points=("90", "72"), revision=1)
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=correction,
        )

    assert "Zagreb A: 1st, 162 points" in response.text
    assert "Manchester A: 2nd, 159 points" in response.text


def test_ballot_saved_elsewhere_is_not_replaced() -> None:
    """A ballot typed while another was being saved is kept, to send as a correction."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        other = _fill_in_ballot(client, zagreb_points=("90", "72"))
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=other,
        )
        round_page = client.get("/tournaments/iv/rounds/1")

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "another ballot was saved for this debate" in response.text
    assert 'value="90"' in response.text
    assert 'name="revision" value="1"' in response.text
    assert "Zagreb A: 4th, 143 points" in round_page.text


def test_sending_a_ballot_twice_saves_it_once() -> None:
    """Pressing the button twice leads to the round, not to a warning."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=ballot,
        )
        saved = client.get("/api/v1/debates/1/ballot")

    assert response.url.path == "/tournaments/iv/rounds/1"
    assert saved.json()["revision"] == 1


def test_saved_ballot_counts_in_the_standings() -> None:
    """The winner is at the top, with its rank, team points, and speaker points."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        page = client.get("/tournaments/iv/team-standings").text

    assert (
        page.index(">1<")
        < page.index("Manchester A")
        < page.index(">3<")
        < page.index(">159<")
        < page.index("Imperial A")
    )


def test_standings_warn_about_missing_ballots() -> None:
    """Standings say that they will change when a round's ballots are not all in."""
    with http_client() as client:
        _draw_debates(client)
        response = client.get("/tournaments/iv/team-standings")

    assert "is missing 1 ballot" in response.text


def test_saved_ballot_counts_in_the_speaker_standings() -> None:
    """The best speaker is ranked first, with points in round 1 and none in round 2."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        client.post("/tournaments/iv/rounds", data={"sequence": 2})
        page = client.get("/tournaments/iv/speaker-standings")

    text = " ".join(page.text.split())
    assert (
        '<td>1</td> <th scope="row">Alan Turing</th> '
        '<td><a href="http://testserver/tournaments/iv/teams/1">Manchester A</a></td> '
        '<td><a href="http://testserver/tournaments/iv/debates/1/preliminary-ballot">'
        "81</a></td> <td></td> <td>81</td>"
    ) in text


def test_speaker_standings_can_be_of_a_ticked_tag() -> None:
    """Imperial A's first speaker is fourth in the tournament and alone has the tag."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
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
        ballot = _fill_in_ballot(client)
        page = client.get("/tournaments/iv/debates/1/preliminary-ballot")
        response = client.get(
            "/tournaments/iv/debates/1/preliminary-ballot/ranking",
            params=ballot,
        )

    assert "/tournaments/iv/debates/1/preliminary-ballot/ranking" in page.text
    assert "Manchester A: 1st, 159 points" in response.text


@pytest.mark.parametrize(
    ("points", "advice"),
    [
        ("", "Every speech needs a speaker, and points from 50 to 100"),
        ("49", "Zagreb A, first speaker: 49"),
    ],
)
def test_unusable_points_are_refused(points: str, advice: str) -> None:
    """A ballot with missing or disallowed points is not saved, and says why."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client, zagreb_points=(points, "72"))
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=ballot,
        )
        saved = client.get("/api/v1/debates/1/ballot")

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "This ballot has not been saved" in response.text
    assert advice in response.text
    assert saved.status_code == http.HTTPStatus.NOT_FOUND


def test_speaker_giving_both_speeches_is_pointed_out() -> None:
    """One speaker can give both speeches, but it is usually a slip."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client, zagreb_speakers=("7", "7"))
        response = client.get(
            "/tournaments/iv/debates/1/preliminary-ballot/ranking",
            params=ballot,
        )

    assert response.text.count("one speaker gave both speeches") == 1


def test_refused_ballot_stays_in_the_form() -> None:
    """A tied ballot can be corrected without typing it all again."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client, zagreb_points=("74", "76"))
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=ballot,
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert 'value="81"' in response.text
    assert response.text.count("selected") == 8


def test_tied_teams_are_named() -> None:
    """Only the teams that are level are named, because their points need checking."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client, zagreb_points=("74", "76"))
        response = client.get(
            "/tournaments/iv/debates/1/preliminary-ballot/ranking",
            params=ballot,
        )

    assert "Oxford A" in response.text
    assert "Zagreb A" in response.text
    assert "Manchester A" not in response.text


def test_ballot_waits_for_speakers() -> None:
    """A team that has lost its speakers is named, with a link to add one."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/teams/1/speakers/1/delete")
        client.post("/tournaments/iv/teams/1/speakers/2/delete")
        response = client.post(
            "/tournaments/iv/debates/1/preliminary-ballot",
            data=ballot,
        )

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "Add a speaker to Manchester A" in response.text


def test_draw_with_a_ballot_is_kept() -> None:
    """A draw cannot be deleted once one of its debates has a ballot."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        refused = client.post(
            "/tournaments/iv/rounds/1/draw/delete",
            data={"debate_ids": [1]},
        )
        response = client.get("/tournaments/iv/rounds/1")

    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Correct ballot" in response.text


def test_speaker_on_a_ballot_is_kept() -> None:
    """A speaker who has spoken is kept, even if their page was opened before."""
    with http_client() as client:
        _draw_debates(client)
        ballot = _fill_in_ballot(client)
        before = client.get("/tournaments/iv/teams/1")
        client.post("/tournaments/iv/debates/1/preliminary-ballot", data=ballot)
        refused = client.post("/tournaments/iv/teams/1/speakers/1/delete")
        after = client.get("/tournaments/iv/teams/1")

    assert "Delete Alan Turing" in before.text
    assert refused.status_code == http.HTTPStatus.CONFLICT
    assert "Delete Alan Turing" not in after.text


def test_ballot_is_only_found_in_its_own_tournament() -> None:
    """A debate has no ballot under another tournament."""
    with http_client() as client:
        _draw_debates(client)
        client.post(
            "/",
            data={"name": "Zagreb Open", "slug": "zagrebopen", "rounds": 1},
        )
        response = client.get("/tournaments/zagrebopen/debates/1/preliminary-ballot")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
