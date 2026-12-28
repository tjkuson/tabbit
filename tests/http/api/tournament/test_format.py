import http

import pytest

from tabbit.testing import http_client


@pytest.mark.parametrize(
    ("method", "path", "fields", "problem"),
    [
        pytest.param(
            http.HTTPMethod.POST,
            "/api/v1/teams",
            {"name": "Oxford A", "tournament_id": 1, "seeding_group": "a"},
            "/problems/no-seeded-rounds",
            id="new team with a seeding group",
        ),
        pytest.param(
            http.HTTPMethod.PATCH,
            "/api/v1/teams/1",
            {"seeding_group": "a"},
            "/problems/no-seeded-rounds",
            id="team with a seeding group",
        ),
        pytest.param(
            http.HTTPMethod.POST,
            "/api/v1/rounds",
            {
                "name": "Round 2",
                "sequence": 2,
                "tournament_id": 1,
                "preparation_choice": "prepared",
            },
            "/problems/no-prepared-rounds",
            id="new prepared round",
        ),
        pytest.param(
            http.HTTPMethod.PATCH,
            "/api/v1/rounds/1",
            {"preparation_choice": "prepared"},
            "/problems/no-prepared-rounds",
            id="prepared round",
        ),
    ],
)
def test_british_parliamentary_has_no_seeded_or_prepared_rounds(
    method: http.HTTPMethod,
    path: str,
    fields: dict[str, object],
    problem: str,
) -> None:
    """Saving either would suggest that the draw takes it into account."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": "british_parliamentary"},
            },
        )
        client.post("/api/v1/teams", json={"name": "Imperial A", "tournament_id": 1})
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 1", "sequence": 1, "tournament_id": 1},
        )
        response = client.request(method, path, json=fields)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


def test_new_tournament_needs_a_format() -> None:
    """It cannot be changed later, so Tabbit does not choose one."""
    with http_client() as client:
        response = client.post(
            "/api/v1/tournaments",
            json={"name": "Manchester IV", "slug": "iv"},
        )
        tournaments = client.get("/api/v1/tournaments").json()

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
    assert tournaments == []


def test_wsdc_tournament_starts_with_the_settings_chosen_for_it() -> None:
    with http_client() as client:
        created = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {
                    "format": "wsdc",
                    "draw_method": "in_advance",
                    "ballot_count": "out_of_three",
                },
            },
        ).json()

    assert created["regulations"] == {
        "format": "wsdc",
        "draw_method": "in_advance",
        "ballot_count": "out_of_three",
    }


def test_director_changes_how_a_wsdc_tournament_is_run() -> None:
    """Each setting starts as the rules say, and changing one keeps the other."""
    with http_client() as client:
        created = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {"format": "wsdc"},
            },
        ).json()
        changed = client.patch(
            "/api/v1/tournaments/1",
            json={"regulations": {"format": "wsdc", "draw_method": "round_by_round"}},
        )

    assert created["draw_schedule"] == "in_advance"
    assert created["regulations"] == {
        "format": "wsdc",
        "draw_method": "by_team_count",
        "ballot_count": "every_ballot",
    }
    assert changed.json() == created | {
        "draw_schedule": "round_by_round",
        "regulations": created["regulations"] | {"draw_method": "round_by_round"},
    }


def test_regulations_can_be_sent_back_as_they_are() -> None:
    """Whoever changes the name can send everything that the tournament had."""
    with http_client() as client:
        created = client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Open",
                "slug": "open",
                "regulations": {"format": "british_parliamentary"},
            },
        ).json()
        changed = client.patch(
            "/api/v1/tournaments/1",
            json={"name": "Manchester IV", "regulations": created["regulations"]},
        )

    assert changed.json() == created | {"name": "Manchester IV"}


@pytest.mark.parametrize(
    ("format_", "other"),
    [
        ("british_parliamentary", "wsdc"),
        ("wsdc", "australs"),
        ("australs", "british_parliamentary"),
    ],
)
def test_tournament_keeps_its_format(format_: str, other: str) -> None:
    """Its teams, draws, and results could not follow it to another."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester IV",
                "slug": "iv",
                "regulations": {"format": format_},
            },
        )
        response = client.patch(
            "/api/v1/tournaments/1",
            json={"regulations": {"format": other}},
        )

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == "/problems/other-format"


def test_wsdc_tournament_starts_with_what_its_rules_say() -> None:
    """The first two rounds are prepared, and any others that the director chooses."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {"format": "wsdc"},
            },
        )
        for sequence in (1, 2, 3):
            client.post(
                "/api/v1/rounds",
                json={
                    "name": f"Round {sequence}",
                    "sequence": sequence,
                    "tournament_id": 1,
                },
            )
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 4",
                "sequence": 4,
                "tournament_id": 1,
                "preparation_choice": "prepared",
            },
        )
        rounds = client.get("/api/v1/rounds", params={"tournament_id": 1}).json()

    assert [round_["smallest_panel"] for round_ in rounds] == [3, 3, 3, 3]
    assert [round_["preparation"] for round_ in rounds] == [
        "prepared",
        "prepared",
        "impromptu",
        "prepared",
    ]


def test_new_round_has_the_smallest_panel_of_the_round_before() -> None:
    """A tournament with five judges on each panel keeps that for its final."""
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {"format": "wsdc"},
            },
        )
        client.post(
            "/api/v1/rounds",
            json={
                "name": "Round 1",
                "sequence": 1,
                "tournament_id": 1,
                "smallest_panel": 5,
            },
        )
        final = client.post(
            "/api/v1/rounds",
            json={
                "name": "Final",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
            },
        )

    assert final.json()["smallest_panel"] == 5


def test_panels_of_a_wsdc_round_are_odd() -> None:
    """Rule 11.2 says that every panel is, so four judges could not be one."""
    round_ = {"name": "Round 1", "sequence": 1, "tournament_id": 1}
    with http_client() as client:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": "Manchester Schools",
                "slug": "schools",
                "regulations": {"format": "wsdc"},
            },
        )
        created = client.post("/api/v1/rounds", json=round_ | {"smallest_panel": 4})
        client.post("/api/v1/rounds", json=round_).raise_for_status()
        changed = client.patch("/api/v1/rounds/1", json={"smallest_panel": 4})

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == "/problems/even-panel"
    assert changed.status_code == http.HTTPStatus.CONFLICT
    assert changed.json()["type"] == "/problems/even-panel"
