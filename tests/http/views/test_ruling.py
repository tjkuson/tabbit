import http
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(
    client: TestClient,
    format_: str,
    *names: str,
    speakers: Sequence[str] = ("Alan Turing", "Ada Lovelace", "Mary Somerville"),
) -> None:
    client.post(
        "/",
        data={
            "name": "Manchester Open",
            "slug": "open",
            "format": format_,
            "rounds": 1,
        },
    )
    for name in names:
        client.post(
            "/tournaments/open/teams",
            data={
                "name": name,
                "speaker_names": speakers,
                "institution_ids": ["none"] * len(speakers),
            },
        )
    client.post("/tournaments/open/rooms", data={"names": "Room 3.204"})


def _draw_final(client: TestClient, *team_ids: int) -> None:
    """Draw a final between these teams, once they have been added."""
    client.delete("/api/v1/rounds/1").raise_for_status()
    client.post(
        "/api/v1/break-categories",
        json={
            "name": "Open",
            "tournament_id": 1,
            "sequence": 1,
            "size": len(team_ids),
            "multiple_breaks": "forbidden",
            "eligibility": {"type": "every_team"},
        },
    )
    client.put(
        "/api/v1/break-categories/1/break",
        json={"team_ids": team_ids, "ties": [team_ids]},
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


@pytest.mark.parametrize("format_", ["wsdc", "australs"])
def test_ruling_is_shown_with_the_round_and_can_be_corrected(format_: str) -> None:
    """The page for it has what was typed before."""
    ruling = {"winning_team_ids": 1, "reason": "Zagreb missed their train."}
    with http_client() as client:
        _add_teams(client, format_, "Manchester", "Zagreb")
        client.post("/api/v1/tournaments/1/preliminary-draw")
        client.post("/api/v1/rounds/1/draw")
        drawn = client.get("/tournaments/open/rounds/1")
        blank = client.get("/tournaments/open/debates/1/ruling")
        ruled = client.post(
            "/tournaments/open/debates/1/ruling",
            data=ruling | {"team_ids": [1, 2], "revision": 0},
        )
        page = client.get("/tournaments/open/debates/1/ruling")
        corrected = client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2],
                "reason": "The fire alarm went off.",
                "revision": 1,
            },
        )

    assert "Enter ruling</a>" in drawn.text
    assert "checked" not in blank.text
    assert "Manchester: won by ruling" in ruled.text
    assert "Zagreb: lost by ruling" in ruled.text
    assert "Correct ruling</a>" in ruled.text
    assert "Enter result</a>" in ruled.text
    assert 'value="1" checked' in page.text
    assert 'value="Zagreb missed their train."' in page.text
    assert "Delete this result" in page.text
    assert "Manchester: does not count" in corrected.text


def test_ranked_debate_has_no_winner_to_choose() -> None:
    with http_client() as client:
        _add_teams(
            client,
            "british_parliamentary",
            "Manchester",
            "Imperial",
            "Oxford",
            "Zagreb",
            speakers=["Alan Turing", "Ada Lovelace"],
        )
        client.post("/tournaments/open/rounds/1/draw").raise_for_status()
        page = client.get("/tournaments/open/debates/1/ruling")
        ruled = client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2, 3, 4],
                "reason": "The fire alarm went off.",
                "revision": 0,
            },
        )

    assert "checkbox" not in page.text
    assert "Oxford: does not count" in ruled.text


def test_final_is_won_by_ruling_before_the_toss() -> None:
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        _draw_final(client, 1, 2)
        drawn = client.get("/tournaments/open/rounds/2")
        without_winner = client.post(
            "/tournaments/open/debates/1/ruling",
            data={"team_ids": [1, 2], "reason": "Zagreb went home.", "revision": 0},
        )
        ruled = client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2],
                "reason": "Zagreb went home.",
                "winning_team_ids": 1,
                "revision": 0,
            },
        )

    assert "Enter toss</a>" in drawn.text
    assert "Enter ruling</a>" in drawn.text
    assert without_winner.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert "The number of teams ticked has to be 1." in without_winner.text
    assert "Manchester (won by ruling)" in ruled.text


def test_one_of_four_teams_wins_a_final_by_ruling() -> None:
    names = ["Manchester", "Imperial", "Oxford", "Zagreb"]
    speakers = ["Alan Turing", "Ada Lovelace"]
    with http_client() as client:
        _add_teams(client, "british_parliamentary", *names, speakers=speakers)
        _draw_final(client, 1, 2, 3, 4)
        page = client.get("/tournaments/open/debates/1/ruling")
        ruled = client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2, 3, 4],
                "reason": "The rest left.",
                "winning_team_ids": 1,
                "revision": 0,
            },
        )

    assert "The team that wins" in page.text
    assert "Manchester (won by ruling)" in ruled.text
    assert ruled.text.count("(lost by ruling)") == 3


@pytest.mark.parametrize(
    ("typed", "status", "reason"),
    [
        pytest.param(
            {"reason": " ", "revision": 1},
            http.HTTPStatus.UNPROCESSABLE_CONTENT,
            "A ruling needs a reason.",
            id="no reason",
        ),
        pytest.param(
            {"reason": "The fire alarm went off.", "revision": 0},
            http.HTTPStatus.CONFLICT,
            "<td>Zagreb went home.</td>",
            id="another ruling saved since the page opened",
        ),
        pytest.param(
            {"reason": "Zagreb went home.", "winning_team_ids": 99, "revision": 1},
            http.HTTPStatus.CONFLICT,
            "",
            id="team from another debate",
        ),
    ],
)
def test_ruling_that_cannot_be_saved(
    typed: dict[str, object],
    status: http.HTTPStatus,
    reason: str,
) -> None:
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        client.post("/tournaments/open/rounds/1/draw").raise_for_status()
        client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2],
                "reason": "Zagreb went home.",
                "winning_team_ids": 1,
                "revision": 0,
            },
        ).raise_for_status()
        response = client.post(
            "/tournaments/open/debates/1/ruling", data=typed | {"team_ids": [1, 2]}
        )

    assert response.status_code == status
    assert reason in response.text


def test_old_page_with_what_is_saved_now_says_so() -> None:
    """The ruling was changed, and changed back, after the page was opened."""
    first = "Zagreb went home."
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Zagreb")
        client.post("/tournaments/open/rounds/1/draw").raise_for_status()
        for revision, reason in enumerate((first, "The fire alarm went off.", first)):
            client.post(
                "/tournaments/open/debates/1/ruling",
                data={"team_ids": [1, 2], "reason": reason, "revision": revision},
            ).raise_for_status()
        response = client.post(
            "/tournaments/open/debates/1/ruling",
            data={"team_ids": [1, 2], "reason": first, "revision": 0},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "its saved result is the same as yours" in response.text


@pytest.mark.parametrize(
    "winning_team_id",
    [
        pytest.param(1, id="team still in the debate"),
        pytest.param(2, id="team that left it"),
    ],
)
def test_old_page_says_that_the_teams_changed(winning_team_id: int) -> None:
    """Manchester was to debate Imperial, and now debates Oxford."""
    teams = {"affirmative": 1, "negative": 3}
    with http_client() as client:
        _add_teams(client, "australs", "Manchester", "Imperial")
        client.post("/tournaments/open/rounds/1/draw").raise_for_status()
        client.post("/api/v1/teams", json={"name": "Oxford", "tournament_id": 1})
        client.patch(
            "/api/v1/rounds/1/draw/teams",
            json={"debates": [{"debate_id": 1, "revision": 0, "team_ids": teams}]},
        ).raise_for_status()
        response = client.post(
            "/tournaments/open/debates/1/ruling",
            data={
                "team_ids": [1, 2],
                "winning_team_ids": winning_team_id,
                "reason": "The fire alarm went off.",
                "revision": 0,
            },
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert "Its teams or their positions were changed." in response.text
    assert "Oxford" in response.text
    assert 'value="The fire alarm went off."' in response.text


def test_forfeit_has_no_ruling() -> None:
    """Manchester's opponent has withdrawn, which has decided the debate."""
    with http_client() as client:
        _add_teams(client, "wsdc", "Manchester", "Zagreb")
        client.post("/tournaments/open/preliminary-draw").raise_for_status()
        client.put("/api/v1/teams/2/withdrawal", json={"round_id": 1})
        withdrawn = client.get("/api/v1/debates/1").json()
        page = client.get("/tournaments/open/debates/1/ruling")

    assert withdrawn["status"] == "forfeited"
    assert page.status_code == http.HTTPStatus.NOT_FOUND
