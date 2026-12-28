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
                "regulations": {"format": "wsdc"},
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
                "regulations": {
                    "format": "wsdc",
                    "draw_method": "in_advance",
                    "ballot_count": "every_ballot",
                },
                "same_institution_rule": "avoid",
                "panel_institution_rule": "never",
            },
        ),
        (
            "/api/v1/teams",
            {
                "name": "Imperial A",
                "abbreviation": "Imp A",
                "tournament_id": 1,
                "kind": "swing",
                "seeding_group": "b",
            },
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
                "preparation_choice": "prepared",
                "smallest_panel": 5,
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
    assert created.json().items() >= ({"id": 3} | fields).items()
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
        ("/api/v1/teams/1", {"kind": "swing"}),
        ("/api/v1/teams/1", {"seeding_group": "a"}),
        ("/api/v1/institutions/1", {"name": "Imperial"}),
        ("/api/v1/institutions/1", {}),
        ("/api/v1/speakers/1", {"name": "Ada"}),
        ("/api/v1/speakers/1", {"institution_id": None}),
        ("/api/v1/judges/1", {"name": "Ada"}),
        ("/api/v1/judges/1", {"institution_id": None}),
        ("/api/v1/judges/1", {"highest_role": "trainee"}),
        ("/api/v1/rooms/1", {"name": "Room 3.204"}),
        ("/api/v1/rooms/1", {}),
        ("/api/v1/conflict-kinds/1", {"name": "Former teammate"}),
        ("/api/v1/conflict-kinds/1", {"level": "avoid"}),
        ("/api/v1/rounds/1", {"name": "Opening round"}),
        ("/api/v1/rounds/1", {"abbreviation": None}),
        ("/api/v1/rounds/1", {"sequence": 2}),
        ("/api/v1/rounds/1", {"preparation_choice": "prepared"}),
        ("/api/v1/rounds/1", {"smallest_panel": 5}),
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
        (
            "/api/v1/tournaments",
            {
                "name": "Imperial IV",
                "slug": "imperialiv",
                "regulations": {"format": "british_parliamentary"},
            },
        ),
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
        ("/api/v1/feedback/1", "Feedback not found."),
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
        "/api/v1/tournaments?slug=open2",
        "/api/v1/institutions?tournament_id=2",
        "/api/v1/teams?tournament_id=2",
        "/api/v1/speakers?tournament_id=2",
        "/api/v1/judges?tournament_id=2",
        "/api/v1/rooms?tournament_id=2",
        "/api/v1/conflict-kinds?tournament_id=2",
        "/api/v1/rounds?tournament_id=2",
        "/api/v1/motions?tournament_id=2",
        "/api/v1/tags?tournament_id=2",
        "/api/v1/break-categories?tournament_id=2",
    ],
)
def test_lists_leave_out_other_tournaments(path: str) -> None:
    """Every resource with ID 2 is in the second tournament."""
    with http_client() as client:
        _add_two_of_each(client)
        found = client.get(path).json()

    assert [resource["id"] for resource in found] == [2]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/speakers?tournament_id=1&team_id=3",
        "/api/v1/motions?tournament_id=1&round_id=3",
    ],
)
def test_lists_are_filtered_in_a_tournament(path: str) -> None:
    """Resource 3 is in the first tournament, with a team and round of its own."""
    with http_client() as client:
        _add_two_of_each(client)
        client.post("/api/v1/teams", json={"name": "Imperial A", "tournament_id": 1})
        client.post(
            "/api/v1/speakers",
            json={"name": "Ada", "team_id": 3, "institution_id": None},
        )
        client.post(
            "/api/v1/rounds",
            json={"name": "Round 2", "sequence": 2, "tournament_id": 1},
        )
        client.post(
            "/api/v1/motions",
            json={"text": "This house would abolish the monarchy", "round_id": 3},
        )
        found = client.get(path).json()

    assert [resource["id"] for resource in found] == [3]


@pytest.mark.parametrize(
    ("path", "fields", "change", "problem"),
    [
        (
            "/api/v1/tournaments",
            {
                "name": "Imperial IV",
                "slug": "imperialiv",
                "regulations": {"format": "british_parliamentary"},
            },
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
