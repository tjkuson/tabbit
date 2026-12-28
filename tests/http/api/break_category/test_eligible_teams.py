import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_teams(client: TestClient, *, teams: int) -> None:
    """Add a tournament with teams, which are level because it has no rounds."""
    client.post(
        "/api/v1/tournaments",
        json={
            "name": "Manchester IV",
            "slug": "manchesteriv",
            "regulations": {"format": "british_parliamentary"},
        },
    )
    for team_id in range(1, teams + 1):
        client.post(
            "/api/v1/teams",
            json={"name": f"Manchester {team_id}", "tournament_id": 1},
        )


def _finish_a_round(client: TestClient, *, points: dict[int, int]) -> None:
    """Hold a round of one debate, where each team's only speaker gets these points.

    The teams are from first place to last.
    """
    for team_id in (1, 2, 3, 4):
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada", "team_id": team_id, "institution_id": None},
        )
    client.post("/api/v1/rooms", json={"name": "Room 3.204", "tournament_id": 1})
    client.post(
        "/api/v1/rounds",
        json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
    )
    team_ids = client.post("/api/v1/rounds/1/draw").json()[0]["team_ids"]
    positions = {team_id: position for position, team_id in team_ids.items()}
    speeches = {
        position: [{"speaker_id": team_id, "points": points[team_id]}] * 2
        for position, team_id in team_ids.items()
    }
    client.put(
        "/api/v1/debates/1/result",
        json={
            "type": "british_parliamentary_preliminary",
            "revision": 0,
            "ranking": [positions[team_id] for team_id in points],
            "speeches": speeches,
        },
    ).raise_for_status()


def _add_category(client: TestClient, name: str, *, sequence: int) -> None:
    """Add a category of four teams that every team can break in."""
    client.post(
        "/api/v1/break-categories",
        json={
            "name": name,
            "tournament_id": 1,
            "sequence": sequence,
            "size": 4,
            "multiple_breaks": "allowed",
            "eligibility": {"type": "every_team"},
        },
    ).raise_for_status()


def test_rule_about_tags_leaves_out_a_team_with_a_speaker_who_has_none() -> None:
    """A team is ESL if both of its speakers are, not if only one is."""
    with http_client() as client:
        _add_teams(client, teams=3)
        for name, team_id in [
            ("Ada", 1),
            ("Alan", 1),
            ("Emmeline", 2),
            ("Marie", 2),
            ("Rosalind", 3),
            ("Dorothy", 3),
        ]:
            client.post(
                "/api/v1/speakers",
                json={"name": name, "team_id": team_id, "institution_id": None},
            )
        client.post("/api/v1/tags", json={"name": "ESL", "tournament_id": 1})
        for speaker_id in (1, 2, 3):
            client.patch(f"/api/v1/speakers/{speaker_id}", json={"tag_ids": [1]})
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "ESL",
                "tournament_id": 1,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {
                    "type": "tag_rule",
                    "speakers": "every",
                    "tag_ids": [1],
                },
            },
        )
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert [team["standing"]["team_id"] for team in eligible] == [1]


def test_eligible_teams_are_ranked_by_the_standings() -> None:
    """They are in order of rank, whether or not they can break."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _finish_a_round(client, points={2: 80, 3: 75, 4: 70, 1: 65})
        _add_category(client, "Open", sequence=1)
        client.patch("/api/v1/break-categories/1", json={"excluded_team_ids": [3]})
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert [
        (team["standing"]["rank"], team["standing"]["team_id"], team["type"])
        for team in eligible
    ] == [
        (1, 2, "contender"),
        (2, 3, "excluded"),
        (3, 4, "contender"),
        (4, 1, "contender"),
    ]


def test_excluding_teams_again_replaces_the_ones_excluded_before() -> None:
    """A team that is left out of the list can break again."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1)
        client.patch("/api/v1/break-categories/1", json={"excluded_team_ids": [2]})
        category = client.patch(
            "/api/v1/break-categories/1",
            json={"excluded_team_ids": [4, 3]},
        ).json()
        eligible = client.get("/api/v1/break-categories/1/eligible-teams").json()

    assert category["excluded_team_ids"] == [3, 4]
    assert [(team["standing"]["team_id"], team["type"]) for team in eligible] == [
        (1, "contender"),
        (2, "contender"),
        (3, "excluded"),
        (4, "excluded"),
    ]


def test_team_of_another_tournament_cannot_be_excluded() -> None:
    """A category only decides which of its own tournament's teams break."""
    with http_client() as client:
        _add_teams(client, teams=4)
        _add_category(client, "Open", sequence=1)
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Zagreb Open",
                "slug": "open",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/teams", json={"name": "Zagreb A", "tournament_id": 2})
        response = client.patch(
            "/api/v1/break-categories/1",
            json={"excluded_team_ids": [1, 5]},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/teams-not-found"
    assert response.json()["team_ids"] == [5]


@pytest.mark.parametrize(
    ("multiple_breaks", "of_breaking_team"),
    [
        pytest.param("forbidden", "breaks_earlier", id="forbidden"),
        pytest.param("allowed", "contender", id="allowed"),
    ],
)
def test_category_can_pass_over_teams_that_break_in_an_earlier_one(
    multiple_breaks: str,
    of_breaking_team: str,
) -> None:
    """At WUDC a team in the open break cannot break as ESL, and at EUDC it can."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1)
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4, 5, 6, 7, 8]]},
        ).raise_for_status()
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "ESL",
                "tournament_id": 1,
                "sequence": 2,
                "size": 4,
                "multiple_breaks": multiple_breaks,
                "eligibility": {"type": "every_team"},
            },
        )
        eligible = client.get("/api/v1/break-categories/2/eligible-teams").json()

    assert [team["type"] for team in eligible] == [
        *[of_breaking_team] * 4,
        *["contender"] * 4,
    ]


def test_eligible_teams_are_listed_with_whether_each_can_break() -> None:
    """A team in two earlier breaks has the earlier of them, unless it is excluded."""
    with http_client() as client:
        _add_teams(client, teams=8)
        _add_category(client, "Open", sequence=1)
        _add_category(client, "ESL", sequence=2)
        client.put(
            "/api/v1/break-categories/2/break",
            json={
                "team_ids": [3, 4, 5, 6],
                "ties": [[3, 4, 5, 6, 1, 2, 7, 8]],
            },
        ).raise_for_status()
        client.put(
            "/api/v1/break-categories/1/break",
            json={"team_ids": [1, 2, 3, 4], "ties": [[1, 2, 3, 4, 5, 6, 7, 8]]},
        ).raise_for_status()
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": 1,
                "sequence": 3,
                "size": 4,
                "multiple_breaks": "forbidden",
                "eligibility": {"type": "every_team"},
                "excluded_team_ids": [6, 7],
            },
        )
        eligible = client.get("/api/v1/break-categories/3/eligible-teams").json()

    assert [
        (team["standing"]["team_id"], team["type"], team.get("break_category_id"))
        for team in eligible
    ] == [
        (1, "breaks_earlier", 1),
        (2, "breaks_earlier", 1),
        (3, "breaks_earlier", 1),
        (4, "breaks_earlier", 1),
        (5, "breaks_earlier", 2),
        (6, "excluded", None),
        (7, "excluded", None),
        (8, "contender", None),
    ]
