import http
from typing import Annotated
from typing import Final
from typing import assert_never

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import break_category as crud
from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations.break_category import TabbitBreakCategoryNameTakenError
from tabbit.database.operations.break_category import (
    TabbitBreakCategorySequenceTakenError,
)
from tabbit.database.operations.break_category import TabbitBreakDrawnError
from tabbit.database.operations.break_category import TabbitBreakMadeError
from tabbit.database.operations.break_category import TabbitRoundsNotFoundError
from tabbit.database.operations.breaks import TabbitEarlierBreakNotMadeError
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.breaks import TabbitTeamInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.tag import TabbitTagsNotFoundError
from tabbit.database.operations.team import TabbitTeamNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import break_category as db_schemas
from tabbit.database.schemas.breaks import MadeBreak
from tabbit.database.session import SessionDep
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.breaks import TabbitBreakNotFromStandingsError
from tabbit.debating.breaks import TabbitTooFewContendersError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BreakDrawn
from tabbit.http.api.problems import BreakMade
from tabbit.http.api.problems import BreakNotFromStandings
from tabbit.http.api.problems import EarlierBreakNotMade
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import PreliminaryRoundUnfinished
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundsNotFound
from tabbit.http.api.problems import SequenceTaken
from tabbit.http.api.problems import TagsNotFound
from tabbit.http.api.problems import TeamInDrawnBreak
from tabbit.http.api.problems import TooFewContenders
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.break_category import BreakCategory
from tabbit.http.api.schemas.break_category import BreakCategoryCreate
from tabbit.http.api.schemas.break_category import BreakCategoryPatch
from tabbit.http.api.schemas.break_category import BreakRounds
from tabbit.http.api.schemas.break_category import ListBreakCategoriesQuery
from tabbit.http.api.schemas.breaks import Break
from tabbit.http.api.schemas.breaks import BreakingTeams
from tabbit.http.api.schemas.breaks import EligibleTeam
from tabbit.http.api.schemas.breaks import eligible_team_from_schema
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.standings import TeamStanding
from tabbit.http.api.schemas.team import Team

break_categories_router: Final = APIRouter(
    prefix="/break-categories",
    tags=[Tags.BREAK],
)


@break_categories_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        NameTaken,
        SequenceTaken,
        TagsNotFound,
        TournamentNotFound,
    ),
)
async def create_break_category(
    request: Request,
    response: Response,
    category: BreakCategoryCreate,
    session: SessionDep,
) -> BreakCategory:
    try:
        db_category = await crud.create_break_category(session, category.to_schema())
    except TabbitBreakCategoryNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitBreakCategorySequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_break_category", category_id=db_category.id),
    )
    return BreakCategory.from_schema(db_category)


@break_categories_router.get(
    "/{category_id}",
    responses=not_found_response("break category"),
)
async def get_break_category(
    category_id: PositiveInt64,
    session: SessionDep,
) -> BreakCategory:
    db_category = await crud.get_break_category(session, category_id)
    if db_category is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    return BreakCategory.from_schema(db_category)


@break_categories_router.delete(
    "/{category_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("break category") | conflict_response(BreakDrawn),
)
async def delete_break_category(
    category_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a break category and its break."""
    try:
        deleted_id = await crud.delete_break_category(session, category_id)
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")


@break_categories_router.patch(
    "/{category_id}",
    responses=not_found_response("break category")
    | conflict_response(
        NameTaken,
        SequenceTaken,
        BreakMade,
        TagsNotFound,
    ),
)
async def patch_break_category(
    category_id: PositiveInt64,
    category_patch: BreakCategoryPatch,
    session: SessionDep,
) -> BreakCategory:
    try:
        db_category = await crud.patch_break_category(
            session,
            category_id,
            category_patch.to_schema(),
        )
    except TabbitBreakCategoryNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitBreakCategorySequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitBreakMadeError as exc:
        raise RefusalError(BreakMade()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    if db_category is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    return BreakCategory.from_schema(db_category)


@break_categories_router.get("")
async def list_break_categories(
    query: Annotated[ListBreakCategoriesQuery, Query()],
    session: SessionDep,
) -> list[BreakCategory]:
    """List break categories by tournament, each tournament's in order of sequence."""
    db_query = db_schemas.ListBreakCategoriesQuery(**query.model_dump())
    db_categories = await crud.list_break_categories(session, db_query)
    return [BreakCategory.from_schema(db_category) for db_category in db_categories]


@break_categories_router.get(
    "/{category_id}/excluded-teams",
    responses=not_found_response("break category"),
)
async def list_excluded_teams(
    category_id: PositiveInt64,
    session: SessionDep,
) -> list[Team]:
    """List the teams that have been excluded from a break, in order of name."""
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    db_teams = await crud.list_excluded_teams(session, category_id)
    return [Team.model_validate(db_team) for db_team in db_teams]


@break_categories_router.put(
    "/{category_id}/excluded-teams/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("break category or team")
    | {http.HTTPStatus.CREATED: {"description": "The team had not been excluded."}},
)
async def exclude_team(
    category_id: PositiveInt64,
    team_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    """Exclude a team from a break. A break that has been made keeps the team."""
    was_excluded = await crud.is_team_excluded(session, category_id, team_id)
    try:
        excluded_from = await crud.exclude_team(session, category_id, team_id)
    except TabbitTeamNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.") from exc
    if excluded_from is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    return Response(
        status_code=(
            http.HTTPStatus.NO_CONTENT if was_excluded else http.HTTPStatus.CREATED
        ),
    )


@break_categories_router.delete(
    "/{category_id}/excluded-teams/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("excluded team"),
)
async def include_team(
    category_id: PositiveInt64,
    team_id: PositiveInt64,
    session: SessionDep,
) -> None:
    included_in = await crud.include_team(session, category_id, team_id)
    if included_in is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Excluded team not found.")


@break_categories_router.get(
    "/{category_id}/rounds",
    responses=not_found_response("break category"),
)
async def get_break_rounds(
    category_id: PositiveInt64,
    session: SessionDep,
) -> BreakRounds:
    """List a category's rounds, in order of sequence."""
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    db_rounds = await crud.list_break_rounds(session, category_id)
    return BreakRounds(round_ids=[db_round.id for db_round in db_rounds])


@break_categories_router.put(
    "/{category_id}/rounds",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("break category")
    | conflict_response(
        RoundsNotFound,
        BreakDrawn,
        RoundDrawn,
    ),
)
async def put_break_rounds(
    category_id: PositiveInt64,
    break_rounds: BreakRounds,
    session: SessionDep,
) -> None:
    """Choose a category's rounds. Several categories can debate in the same round.

    Once the category has debates, its drawn rounds stay first and it keeps its number
    of rounds.
    """
    try:
        chosen_for = await crud.set_break_rounds(
            session,
            category_id,
            set(break_rounds.round_ids),
        )
    except TabbitRoundsNotFoundError as exc:
        raise RefusalError(RoundsNotFound(round_ids=sorted(exc.round_ids))) from exc
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    if chosen_for is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")


@break_categories_router.get(
    "/{category_id}/eligible-teams",
    responses=not_found_response("break category"),
)
async def list_eligible_teams(
    category_id: PositiveInt64,
    session: SessionDep,
) -> list[EligibleTeam]:
    """List the teams that are eligible for a category, from the best."""
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    eligible = await breaks_crud.list_eligible_teams(session, category_id)
    return [eligible_team_from_schema(entry) for entry in eligible]


@break_categories_router.get(
    "/{category_id}/contenders",
    responses=not_found_response("break category"),
)
async def list_contenders(
    category_id: PositiveInt64,
    session: SessionDep,
) -> list[TeamStanding]:
    """List the teams that can break in a category, from the best."""
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    contenders = await breaks_crud.list_contenders(session, category_id)
    return [TeamStanding.from_domain(entry.standing) for entry in contenders]


@break_categories_router.put(
    "/{category_id}/break",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("break category")
    | conflict_response(
        BreakDrawn,
        PreliminaryRoundUnfinished,
        EarlierBreakNotMade,
        TooFewContenders,
        BreakNotFromStandings,
        TeamInDrawnBreak,
    )
    | {http.HTTPStatus.CREATED: {"description": "The break had not been made."}},
)
async def put_break(
    category_id: PositiveInt64,
    breaking_teams: BreakingTeams,
    session: SessionDep,
) -> Response:
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    was_made = await crud.is_break_made(session, category_id)
    try:
        await breaks_crud.make_break(session, category_id, breaking_teams.team_ids)
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
    except TabbitPreliminaryRoundUnfinishedError as exc:
        raise RefusalError(PreliminaryRoundUnfinished()) from exc
    except TabbitEarlierBreakNotMadeError as exc:
        raise RefusalError(EarlierBreakNotMade()) from exc
    except TabbitTooFewContendersError as exc:
        refusal = TooFewContenders(contender_count=exc.contender_count)
        raise RefusalError(refusal) from exc
    except TabbitBreakNotFromStandingsError as exc:
        raise RefusalError(BreakNotFromStandings()) from exc
    except TabbitTeamInDrawnBreakError as exc:
        refusal = TeamInDrawnBreak(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    return Response(
        status_code=http.HTTPStatus.NO_CONTENT if was_made else http.HTTPStatus.CREATED,
    )


@break_categories_router.get(
    "/{category_id}/break",
    responses=not_found_response("break"),
)
async def get_break(
    category_id: PositiveInt64,
    session: SessionDep,
) -> Break:
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break not found.")

    made = await breaks_crud.get_break(session, category_id)
    match made:
        case BreakNotMade():
            raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break not found.")
        case MadeBreak():
            return Break.from_schema(made)
        case _:  # pragma: no cover
            assert_never(made)


@break_categories_router.delete(
    "/{category_id}/break",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("break") | conflict_response(BreakDrawn),
)
async def delete_break(
    category_id: PositiveInt64,
    session: SessionDep,
) -> None:
    if not await crud.is_break_made(session, category_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break not found.")

    try:
        await breaks_crud.delete_break(session, category_id)
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
