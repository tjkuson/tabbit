import http

import pytest
from fastapi.testclient import TestClient

from tabbit.testing import http_client


def _add_two_of_each(client: TestClient) -> None:
    """Add two tournaments, and one of every other resource to each."""
    for tournament_id, city in [(1, "Manchester"), (2, "Zagreb")]:
        client.post(
            "/api/v1/tournaments",
            json={
                "name": f"{city} Open",
                "abbreviation": city,
                "slug": f"open{tournament_id}",
            },
        )
        client.post(
            "/api/v1/institutions",
            json={"name": f"University of {city}", "tournament_id": tournament_id},
        )
        client.post(
            "/api/v1/teams",
            json={
                "name": f"{city} A",
                "abbreviation": city,
                "tournament_id": tournament_id,
            },
        )
        client.post(
            "/api/v1/speakers",
            json={
                "name": f"Alan of {city}",
                "team_id": tournament_id,
                "institution_id": tournament_id,
            },
        )
        client.post(
            "/api/v1/judges",
            json={
                "name": f"Emmeline of {city}",
                "tournament_id": tournament_id,
                "institution_id": tournament_id,
                "highest_role": "panellist",
                "base_score": 5,
            },
        )
        client.post(
            "/api/v1/rooms",
            json={"name": f"{city} 3.204", "tournament_id": tournament_id},
        )
        client.post(
            "/api/v1/conflict-kinds",
            json={
                "name": f"{city} coach",
                "level": "never",
                "tournament_id": tournament_id,
            },
        )
        client.post(
            "/api/v1/rounds",
            json={
                "name": f"{city} Round 1",
                "abbreviation": "R1",
                "sequence": 1,
                "tournament_id": tournament_id,
            },
        )
        client.post(
            "/api/v1/motions",
            json={
                "text": f"This house would move to {city}",
                "infoslide": f"{city} is a city.",
                "round_id": tournament_id,
            },
        )
        client.post(
            "/api/v1/tags",
            json={"name": f"{city} novice", "tournament_id": tournament_id},
        )
        client.post(
            "/api/v1/break-categories",
            json={
                "name": "Novice",
                "tournament_id": tournament_id,
                "sequence": 1,
                "size": 4,
                "multiple_breaks": "allowed",
                "eligibility": {
                    "type": "tag_rule",
                    "speakers": "every",
                    "tag_ids": [tournament_id],
                },
            },
        )


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        (
            "/api/v1/tournaments",
            {
                "name": "Imperial IV",
                "abbreviation": "IIV",
                "slug": "imperialiv",
                "same_institution_rule": "avoid",
                "panel_institution_rule": "never",
            },
        ),
        (
            "/api/v1/teams",
            {"name": "Imperial A", "abbreviation": "Imp A", "tournament_id": 1},
        ),
        ("/api/v1/institutions", {"name": "Imperial", "tournament_id": 1}),
        ("/api/v1/speakers", {"name": "Ada", "team_id": 1, "institution_id": 1}),
        (
            "/api/v1/judges",
            {
                "name": "Ada",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
        ("/api/v1/rooms", {"name": "Room 3.204", "tournament_id": 1}),
        (
            "/api/v1/conflict-kinds",
            {"name": "Former teammate", "level": "avoid", "tournament_id": 1},
        ),
        (
            "/api/v1/rounds",
            {
                "name": "Semi-finals",
                "abbreviation": "SF",
                "sequence": 1,
                "tournament_id": 1,
                "kind": "elimination",
                "adjudication": "closed",
            },
        ),
        (
            "/api/v1/motions",
            {
                "text": "This house would abolish the monarchy",
                "infoslide": "The monarch is the head of state.",
                "round_id": 1,
            },
        ),
        ("/api/v1/tags", {"name": "ESL", "tournament_id": 1}),
        (
            "/api/v1/break-categories",
            {
                "name": "Open",
                "tournament_id": 1,
                "sequence": 2,
                "size": 48,
                "multiple_breaks": "forbidden",
                "eligibility": {"type": "every_team"},
            },
        ),
    ],
)
def test_created_resource_can_be_fetched(
    path: str,
    fields: dict[str, object],
) -> None:
    """Creating a resource returns it, and says where to find it."""
    with http_client() as client:
        _add_two_of_each(client)
        created = client.post(path, json=fields)
        fetched = client.get(created.headers["Location"])

    assert created.status_code == http.HTTPStatus.CREATED
    assert created.json() == {"id": 3} | fields
    assert fetched.json() == created.json()


@pytest.mark.parametrize(
    ("path", "change"),
    [
        ("/api/v1/tournaments/1", {"name": "Manchester IV"}),
        ("/api/v1/tournaments/1", {"abbreviation": None}),
        ("/api/v1/tournaments/1", {"slug": "manchesteriv"}),
        ("/api/v1/tournaments/1", {"same_institution_rule": "ignore"}),
        ("/api/v1/tournaments/1", {"panel_institution_rule": "ignore"}),
        ("/api/v1/teams/1", {"name": "Manchester B"}),
        ("/api/v1/teams/1", {"abbreviation": None}),
        ("/api/v1/institutions/1", {"name": "Imperial"}),
        ("/api/v1/institutions/1", {}),
        ("/api/v1/speakers/1", {"name": "Ada"}),
        ("/api/v1/speakers/1", {"institution_id": None}),
        ("/api/v1/judges/1", {"name": "Ada"}),
        ("/api/v1/judges/1", {"institution_id": None}),
        ("/api/v1/judges/1", {"highest_role": "trainee"}),
        ("/api/v1/judges/1", {"base_score": 8}),
        ("/api/v1/rooms/1", {"name": "Room 3.204"}),
        ("/api/v1/rooms/1", {}),
        ("/api/v1/conflict-kinds/1", {"name": "Former teammate"}),
        ("/api/v1/conflict-kinds/1", {"level": "avoid"}),
        ("/api/v1/rounds/1", {"name": "Opening round"}),
        ("/api/v1/rounds/1", {"abbreviation": None}),
        ("/api/v1/rounds/1", {"sequence": 2}),
        ("/api/v1/motions/1", {"text": "This house would stay in Manchester"}),
        ("/api/v1/motions/1", {"infoslide": None}),
        ("/api/v1/tags/1", {"name": "ESL"}),
        ("/api/v1/tags/1", {}),
        ("/api/v1/break-categories/1", {"name": "Pro-Am"}),
        ("/api/v1/break-categories/1", {"sequence": 2}),
        ("/api/v1/break-categories/1", {"size": 6}),
        ("/api/v1/break-categories/1", {"multiple_breaks": "forbidden"}),
        ("/api/v1/break-categories/1", {"eligibility": {"type": "every_team"}}),
        (
            "/api/v1/break-categories/1",
            {
                "eligibility": {
                    "type": "tag_rule",
                    "speakers": "only_some",
                    "tag_ids": [1],
                },
            },
        ),
    ],
)
def test_only_the_fields_sent_are_changed(
    path: str,
    change: dict[str, object],
) -> None:
    """A field that is left out is kept, and one that is null is cleared."""
    with http_client() as client:
        _add_two_of_each(client)
        before = client.get(path).json()
        changed = client.patch(path, json=change)
        after = client.get(path).json()

    assert changed.status_code == http.HTTPStatus.OK
    assert changed.json() == before | change
    assert after == before | change


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/api/v1/tournaments", {"name": "Imperial IV", "slug": "imperialiv"}),
        ("/api/v1/teams", {"name": "Imperial A", "tournament_id": 1}),
        ("/api/v1/institutions", {"name": "Imperial", "tournament_id": 1}),
        ("/api/v1/speakers", {"name": "Ada", "team_id": 1, "institution_id": None}),
        (
            "/api/v1/judges",
            {
                "name": "Ada",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
        ("/api/v1/rooms", {"name": "Room 3.204", "tournament_id": 1}),
        (
            "/api/v1/conflict-kinds",
            {"name": "Former teammate", "level": "avoid", "tournament_id": 1},
        ),
        ("/api/v1/rounds", {"name": "Round 2", "sequence": 2, "tournament_id": 1}),
        ("/api/v1/motions", {"text": "This house would", "round_id": 1}),
        ("/api/v1/tags", {"name": "ESL", "tournament_id": 1}),
        (
            "/api/v1/break-categories",
            {
                "name": "Open",
                "tournament_id": 1,
                "sequence": 2,
                "size": 48,
                "multiple_breaks": "forbidden",
                "eligibility": {"type": "every_team"},
            },
        ),
    ],
)
def test_deleted_resource_stays_deleted(
    path: str,
    fields: dict[str, object],
) -> None:
    """The next resource does not take its ID, which an old page could still use."""
    with http_client() as client:
        _add_two_of_each(client)
        location = client.post(path, json=fields).headers["Location"]
        deleted = client.delete(location)
        client.post(path, json=fields)
        response = client.get(location)

    assert deleted.status_code == http.HTTPStatus.NO_CONTENT
    assert response.status_code == http.HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    "method",
    [http.HTTPMethod.GET, http.HTTPMethod.PATCH, http.HTTPMethod.DELETE],
)
@pytest.mark.parametrize(
    ("path", "detail"),
    [
        ("/api/v1/tournaments/1", "Tournament not found."),
        ("/api/v1/teams/1", "Team not found."),
        ("/api/v1/conflict-kinds/1", "Kind of conflict not found."),
        ("/api/v1/institutions/1", "Institution not found."),
        ("/api/v1/speakers/1", "Speaker not found."),
        ("/api/v1/judges/1", "Judge not found."),
        ("/api/v1/rooms/1", "Room not found."),
        ("/api/v1/rounds/1", "Round not found."),
        ("/api/v1/motions/1", "Motion not found."),
        ("/api/v1/tags/1", "Tag not found."),
        ("/api/v1/break-categories/1", "Break category not found."),
    ],
)
def test_missing_resource_is_not_found(
    method: http.HTTPMethod,
    path: str,
    detail: str,
) -> None:
    """A resource that does not exist cannot be fetched, changed, or deleted."""
    with http_client() as client:
        response = client.request(method, path, json={})

    assert response.status_code == http.HTTPStatus.NOT_FOUND
    assert response.json()["detail"] == detail


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/tournaments",
        "/api/v1/institutions",
        "/api/v1/teams",
        "/api/v1/speakers",
        "/api/v1/judges",
        "/api/v1/rooms",
        "/api/v1/conflict-kinds",
        "/api/v1/rounds",
        "/api/v1/motions",
        "/api/v1/tags",
        "/api/v1/break-categories",
    ],
)
def test_lists_are_paged(path: str) -> None:
    """A list can be cut short by its limit, and started later by its offset."""
    with http_client() as client:
        _add_two_of_each(client)
        first_page = client.get(path, params={"limit": 1}).json()
        rest = client.get(path, params={"offset": 1}).json()

    assert [resource["id"] for resource in first_page] == [1]
    assert [resource["id"] for resource in rest] == [2]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/tournaments?name=zagreb",
        "/api/v1/institutions?name=zagreb",
        "/api/v1/institutions?tournament_id=2",
        "/api/v1/teams?name=zagreb",
        "/api/v1/teams?tournament_id=2",
        "/api/v1/speakers?name=zagreb",
        "/api/v1/speakers?team_id=2",
        "/api/v1/speakers?tournament_id=2",
        "/api/v1/judges?name=zagreb",
        "/api/v1/judges?tournament_id=2",
        "/api/v1/rooms?name=zagreb",
        "/api/v1/rooms?tournament_id=2",
        "/api/v1/conflict-kinds?name=zagreb",
        "/api/v1/conflict-kinds?tournament_id=2",
        "/api/v1/rounds?name=zagreb",
        "/api/v1/rounds?tournament_id=2",
        "/api/v1/motions?text=zagreb",
        "/api/v1/motions?round_id=2",
        "/api/v1/tags?name=zagreb",
        "/api/v1/tags?tournament_id=2",
        "/api/v1/tags?speaker_id=2",
        "/api/v1/tags?judge_id=2",
        "/api/v1/break-categories?tournament_id=2",
    ],
)
def test_lists_are_filtered(path: str) -> None:
    """Text is found anywhere in a field, ignoring case."""
    with http_client() as client:
        _add_two_of_each(client)
        client.post("/api/v1/tags/2/speakers", json={"speaker_ids": [2]})
        client.post("/api/v1/tags/2/judges", json={"judge_ids": [2]})
        found = client.get(path).json()

    assert [resource["id"] for resource in found] == [2]


def test_search_treats_symbols_as_text() -> None:
    """A percent sign is not a wildcard."""
    with http_client() as client:
        _add_two_of_each(client)
        client.post("/api/v1/teams", json={"name": "100% Zagreb", "tournament_id": 1})
        teams = client.get("/api/v1/teams", params={"name": "%"}).json()

    assert [team["name"] for team in teams] == ["100% Zagreb"]


@pytest.mark.parametrize(
    ("path", "fields", "change", "problem"),
    [
        (
            "/api/v1/tournaments",
            {"name": "Imperial IV", "slug": "imperialiv"},
            {"slug": "imperialiv"},
            "/problems/slug-taken",
        ),
        (
            "/api/v1/teams",
            {"name": "Imperial A", "tournament_id": 1},
            {"name": "Imperial A"},
            "/problems/name-taken",
        ),
        (
            "/api/v1/institutions",
            {"name": "Imperial", "tournament_id": 1},
            {"name": "Imperial"},
            "/problems/name-taken",
        ),
        (
            "/api/v1/conflict-kinds",
            {"name": "Coach", "level": "never", "tournament_id": 1},
            {"name": "Coach"},
            "/problems/name-taken",
        ),
        (
            "/api/v1/rooms",
            {"name": "Room 3.204", "tournament_id": 1},
            {"name": "Room 3.204"},
            "/problems/name-taken",
        ),
        (
            "/api/v1/rounds",
            {"name": "Round 2", "sequence": 2, "tournament_id": 1},
            {"sequence": 2},
            "/problems/sequence-taken",
        ),
        (
            "/api/v1/tags",
            {"name": "ESL", "tournament_id": 1},
            {"name": "ESL"},
            "/problems/name-taken",
        ),
        (
            "/api/v1/break-categories",
            {
                "name": "Open",
                "tournament_id": 1,
                "sequence": 2,
                "size": 48,
                "multiple_breaks": "forbidden",
                "eligibility": {"type": "every_team"},
            },
            {"name": "Open"},
            "/problems/name-taken",
        ),
    ],
)
def test_duplicate_is_refused(
    path: str,
    fields: dict[str, object],
    change: dict[str, str | int],
    problem: str,
) -> None:
    """A resource cannot become a duplicate, when it is created or later."""
    with http_client() as client:
        _add_two_of_each(client)
        client.post(path, json=fields)
        created = client.post(path, json=fields)
        changed = client.patch(f"{path}/1", json=change)

    assert created.status_code == http.HTTPStatus.CONFLICT
    assert changed.status_code == http.HTTPStatus.CONFLICT
    assert created.json()["type"] == problem
    assert changed.json()["type"] == problem


@pytest.mark.parametrize(
    "path",
    ["/api/v1/institutions", "/api/v1/teams", "/api/v1/rooms", "/api/v1/tags"],
)
def test_tournaments_can_use_the_same_name(path: str) -> None:
    """A name only has to be unique in its own tournament."""
    with http_client() as client:
        _add_two_of_each(client)
        client.post(path, json={"name": "Imperial", "tournament_id": 1})
        response = client.post(path, json={"name": "Imperial", "tournament_id": 2})

    assert response.status_code == http.HTTPStatus.CREATED


@pytest.mark.parametrize(
    ("path", "fields", "problem"),
    [
        (
            "/api/v1/teams",
            {"name": "Manchester A", "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/institutions",
            {"name": "Manchester", "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/judges",
            {
                "name": "Ada",
                "tournament_id": 1,
                "institution_id": None,
                "highest_role": "chair",
                "base_score": 8,
            },
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/rooms",
            {"name": "Room 3.204", "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/conflict-kinds",
            {"name": "Coach", "level": "never", "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/rounds",
            {"name": "Round 1", "sequence": 1, "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/tags",
            {"name": "Novice", "tournament_id": 1},
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/break-categories",
            {
                "name": "Open",
                "tournament_id": 1,
                "sequence": 1,
                "size": 48,
                "multiple_breaks": "forbidden",
                "eligibility": {"type": "every_team"},
            },
            "/problems/tournament-not-found",
        ),
        (
            "/api/v1/motions",
            {"text": "This house would move to Manchester", "round_id": 1},
            "/problems/round-not-found",
        ),
        (
            "/api/v1/speakers",
            {"name": "Ada", "team_id": 1, "institution_id": None},
            "/problems/team-not-found",
        ),
    ],
)
def test_resource_needs_a_parent_that_exists(
    path: str,
    fields: dict[str, object],
    problem: str,
) -> None:
    """Nothing can be added to a tournament, round, or team that does not exist."""
    with http_client() as client:
        response = client.post(path, json=fields)

    assert response.status_code == http.HTTPStatus.CONFLICT
    assert response.json()["type"] == problem


@pytest.mark.parametrize("base_score", [0, 11])
def test_base_score_has_limits(base_score: int) -> None:
    """A judge's base score is from 1 to 10, so that directors all use one scale."""
    with http_client() as client:
        _add_two_of_each(client)
        response = client.patch("/api/v1/judges/1", json={"base_score": base_score})

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT


@pytest.mark.parametrize(
    ("path", "fields"),
    [
        ("/api/v1/speakers", {"name": "Ada", "team_id": 1}),
        (
            "/api/v1/judges",
            {
                "name": "Ada",
                "tournament_id": 1,
                "highest_role": "chair",
                "base_score": 8,
            },
        ),
    ],
)
def test_institution_cannot_be_forgotten(
    path: str,
    fields: dict[str, str | int],
) -> None:
    """Leaving it out by mistake would hide a person's conflicts."""
    with http_client() as client:
        _add_two_of_each(client)
        response = client.post(path, json=fields)

    assert response.status_code == http.HTTPStatus.UNPROCESSABLE_CONTENT
