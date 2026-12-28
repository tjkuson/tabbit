import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient) -> None:
    """Add four teams and a room. Speakers 1 and 2 are in team 1, and so on."""
    client.post(
        "/api/v1/tournaments",
        json={"name": "Manchester IV", "slug": "iv", "format": "british_parliamentary"},
    )
    for team in ("Manchester A", "Imperial A", "Oxford A", "Zagreb A"):
        client.post("/api/v1/teams", json={"name": team, "tournament_id": 1})
    for name, team_id in (
        ("Emmeline Pankhurst", 1),
        ("Alan Turing", 1),
        ("Rosalind Franklin", 2),
        ("Alexander Fleming", 2),
        ("Dorothy Hodgkin", 3),
        ("Edmond Halley", 3),
        ("Milka Trnina", 4),
        ("Vladimir Prelog", 4),
    ):
        client.post(
            "/api/v1/speakers",
            json={"name": name, "team_id": team_id, "institution_id": None},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})


def _save_result(
    client: TestClient,
    debate_id: int,
    speeches: dict[int, list[dict[str, int]]],
) -> None:
    """Save a result from the two speeches of each team, by the ID of the team."""
    debate = client.get(f"/api/v1/debates/{debate_id}").json()
    response = client.put(
        f"/api/v1/debates/{debate_id}/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "speeches": {
                position: speeches[team_id]
                for position, team_id in debate["team_ids"].items()
            },
        },
    )
    response.raise_for_status()


def test_speaker_standings_add_up_the_rounds() -> None:
    """Round 1 was added after round 2, so its ID is 2 and its debate's is 1."""
    with http_client() as client:
        _add_teams(client)
        for name, sequence in (("Round 2", 2), ("Round 1", 1)):
            client.post(
                "/api/v1/rounds",
                json={"name": name, "sequence": sequence, "tournament_id": 1},
            )
        client.post("/api/v1/rounds/2/draw")
        _save_result(
            client,
            debate_id=1,
            speeches={
                1: [{"speaker_id": 1, "points": 80}, {"speaker_id": 2, "points": 79}],
                2: [{"speaker_id": 3, "points": 78}, {"speaker_id": 4, "points": 77}],
                3: [{"speaker_id": 5, "points": 76}, {"speaker_id": 6, "points": 74}],
                4: [{"speaker_id": 7, "points": 73}, {"speaker_id": 8, "points": 71}],
            },
        )
        client.post("/api/v1/rounds/1/draw")
        _save_result(
            client,
            debate_id=2,
            speeches={
                1: [{"speaker_id": 1, "points": 74}, {"speaker_id": 2, "points": 76}],
                2: [{"speaker_id": 3, "points": 82}, {"speaker_id": 4, "points": 80}],
                3: [{"speaker_id": 5, "points": 70}, {"speaker_id": 6, "points": 73}],
                4: [{"speaker_id": 7, "points": 75}, {"speaker_id": 8, "points": 78}],
            },
        )
        response = client.get("/api/v1/tournaments/1/speaker-standings")

    standings = response.json()
    assert response.status_code == http.HTTPStatus.OK
    assert standings[0] == {
        "type": "british_parliamentary",
        "rank": 1,
        "speaker_id": 3,
        "total": 160,
        "speeches": [
            {"round_id": 2, "debate_id": 1, "points": 78},
            {"round_id": 1, "debate_id": 2, "points": 82},
        ],
    }
    assert [
        (standing["rank"], standing["speaker_id"], standing["total"])
        for standing in standings
    ] == [
        (1, 3, 160),
        (2, 4, 157),
        (3, 2, 155),
        (4, 1, 154),
        (5, 8, 149),
        (6, 7, 148),
        (7, 6, 147),
        (8, 5, 146),
    ]


def test_speakers_with_one_of_the_tags_are_ranked_among_themselves() -> None:
    """Speakers 4, 6, and 8 are fourth, sixth, and eighth. Speaker 1 is only Novice."""
    with http_client() as client:
        _add_teams(client)
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        client.post("/api/v1/rounds/1/draw")
        _save_result(
            client,
            debate_id=1,
            speeches={
                1: [{"speaker_id": 1, "points": 80}, {"speaker_id": 2, "points": 79}],
                2: [{"speaker_id": 3, "points": 78}, {"speaker_id": 4, "points": 77}],
                3: [{"speaker_id": 5, "points": 76}, {"speaker_id": 6, "points": 74}],
                4: [{"speaker_id": 7, "points": 73}, {"speaker_id": 8, "points": 71}],
            },
        )
        for name in ("ESL", "EFL", "Novice"):
            client.post("/api/v1/tags", json={"name": name, "tournament_id": 1})
        for speaker_id, tag_id in [(4, 1), (8, 1), (6, 2), (1, 3)]:
            client.patch(f"/api/v1/speakers/{speaker_id}", json={"tag_ids": [tag_id]})
        response = client.get(
            "/api/v1/tournaments/1/speaker-standings?tag_ids=1&tag_ids=2",
        )

    assert [
        (standing["rank"], standing["speaker_id"], standing["total"])
        for standing in response.json()
    ] == [(1, 4, 77), (2, 6, 74), (3, 8, 71)]


def test_speaker_standings_leave_out_other_tournaments() -> None:
    """Nobody has spoken, so the only speaker of the second tournament is first."""
    with http_client() as client:
        for name, slug in (("Manchester IV", "iv"), ("Zagreb Open", "open")):
            client.post(
                "/api/v1/tournaments",
                json={"name": name, "slug": slug, "format": "british_parliamentary"},
            )
        for team, tournament_id in (("Manchester A", 1), ("Zagreb A", 2)):
            client.post(
                "/api/v1/teams",
                json={"name": team, "tournament_id": tournament_id},
            )
        for name, team_id in (("Emmeline Pankhurst", 1), ("Milka Trnina", 2)):
            client.post(
                "/api/v1/speakers",
                json={"name": name, "team_id": team_id, "institution_id": None},
            )
        standings = client.get("/api/v1/tournaments/2/speaker-standings").json()

    assert standings == [
        {
            "type": "british_parliamentary",
            "rank": 1,
            "speaker_id": 2,
            "total": 0,
            "speeches": [],
        },
    ]


@pytest.mark.parametrize("standings", ["speaker-standings", "reply-standings"])
def test_missing_tournament_has_no_speaker_standings(standings: str) -> None:
    """Nothing has been added, so there is no tournament 1."""
    with http_client() as client:
        response = client.get(f"/api/v1/tournaments/1/{standings}")

    assert response.status_code == http.HTTPStatus.NOT_FOUND
