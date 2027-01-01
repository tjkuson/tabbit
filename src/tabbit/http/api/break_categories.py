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
from tabbit.database.operations.breaks import TabbitBreakProposalOutOfDateError
from tabbit.database.operations.breaks import TabbitEarlierBreakNotMadeError
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.breaks import TabbitTeamInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.tag import TabbitTagsNotFoundError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.breaks import MadeBreak
from tabbit.database.session import SessionDep
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.breaks import TabbitTooFewContendersError
from tabbit.debating.elimination import TabbitBreakSizeError
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BreakDrawn
from tabbit.http.api.problems import BreakMade
from tabbit.http.api.problems import BreakProposalOutOfDate
from tabbit.http.api.problems import BreakSizeNotAllowed
from tabbit.http.api.problems import EarlierBreakNotMade
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import PreliminaryRoundUnfinished
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundsNotFound
from tabbit.http.api.problems import SequenceTaken
from tabbit.http.api.problems import TagsNotFound
from tabbit.http.api.problems import TeamInDrawnBreak
from tabbit.http.api.problems import TeamsNotFound
from tabbit.http.api.problems import TooFewContenders
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.break_category import BreakCategory
from tabbit.http.api.schemas.break_category import BreakCategoryCreate
from tabbit.http.api.schemas.break_category import BreakCategoryPatch
from tabbit.http.api.schemas.breaks import Break
from tabbit.http.api.schemas.breaks import BreakChoice
from tabbit.http.api.schemas.breaks import BreakProposal
from tabbit.http.api.schemas.breaks import EligibleTeam
from tabbit.http.api.schemas.breaks import break_proposal_from_domain
from tabbit.http.api.schemas.breaks import eligible_team_from_schema
from tabbit.http.api.schemas.fields import InTournament
from tabbit.http.api.schemas.fields import PositiveInt64

break_categories_router: Final = APIRouter(
    prefix="/break-categories",
    tags=[Tags.BREAK],
)


@break_categories_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        NameTaken,
        SequenceTaken,
        TagsNotFound,
        TeamsNotFound,
        RoundsNotFound,
        RoundDrawn,
        TournamentNotFound,
        BreakSizeNotAllowed,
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
    except TabbitBreakSizeError as exc:
        raise RefusalError(BreakSizeNotAllowed()) from exc
    except TabbitBreakCategoryNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitBreakCategorySequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    except TabbitTeamsNotFoundError as exc:
        raise RefusalError(TeamsNotFound(team_ids=sorted(exc.team_ids))) from exc
    except TabbitRoundsNotFoundError as exc:
        raise RefusalError(RoundsNotFound(round_ids=sorted(exc.round_ids))) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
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
        TeamsNotFound,
        RoundsNotFound,
        RoundDrawn,
        BreakDrawn,
        BreakSizeNotAllowed,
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
    except TabbitBreakSizeError as exc:
        raise RefusalError(BreakSizeNotAllowed()) from exc
    except TabbitBreakCategoryNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitBreakCategorySequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitBreakMadeError as exc:
        raise RefusalError(BreakMade()) from exc
    except TabbitTagsNotFoundError as exc:
        raise RefusalError(TagsNotFound(tag_ids=sorted(exc.tag_ids))) from exc
    except TabbitTeamsNotFoundError as exc:
        raise RefusalError(TeamsNotFound(team_ids=sorted(exc.team_ids))) from exc
    except TabbitRoundsNotFoundError as exc:
        raise RefusalError(RoundsNotFound(round_ids=sorted(exc.round_ids))) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
    if db_category is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    return BreakCategory.from_schema(db_category)


@break_categories_router.get("")
async def list_break_categories(
    query: Annotated[InTournament, Query()],
    session: SessionDep,
) -> list[BreakCategory]:
    """List a tournament's break categories, in order of sequence."""
    db_categories = await crud.list_break_categories(session, query.tournament_id)
    return [BreakCategory.from_schema(db_category) for db_category in db_categories]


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

    category_break = await breaks_crud.load_category_break(session, category_id)
    return [eligible_team_from_schema(entry) for entry in category_break.eligible]


@break_categories_router.get(
    "/{category_id}/break/proposal",
    responses=not_found_response("break category")
    | conflict_response(
        PreliminaryRoundUnfinished,
        EarlierBreakNotMade,
        TooFewContenders,
    ),
)
async def get_break_proposal(
    category_id: PositiveInt64,
    session: SessionDep,
    order: Annotated[
        list[PositiveInt64],
        Query(
            description=(
                "The IDs of teams in the order that the tab director puts them in. "
                "This only counts between teams that are level."
            ),
            examples=[[4, 2, 5]],
            default_factory=list,
        ),
    ],
) -> BreakProposal:
    """Work out who breaks in a category, without making the break."""
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    try:
        proposal = await breaks_crud.propose_break(session, category_id, [order])
    except TabbitPreliminaryRoundUnfinishedError as exc:
        raise RefusalError(PreliminaryRoundUnfinished()) from exc
    except TabbitEarlierBreakNotMadeError as exc:
        raise RefusalError(EarlierBreakNotMade()) from exc
    except TabbitTooFewContendersError as exc:
        refusal = TooFewContenders(contender_count=exc.contender_count)
        raise RefusalError(refusal) from exc
    return break_proposal_from_domain(proposal)


@break_categories_router.put(
    "/{category_id}/break",
    responses=not_found_response("break category")
    | conflict_response(
        BreakDrawn,
        PreliminaryRoundUnfinished,
        EarlierBreakNotMade,
        TooFewContenders,
        BreakProposalOutOfDate,
        TeamInDrawnBreak,
    )
    | {
        http.HTTPStatus.CREATED: {
            "model": Break,
            "description": "The break had not been made.",
        },
    },
)
async def put_break(
    category_id: PositiveInt64,
    choice: BreakChoice,
    response: Response,
    session: SessionDep,
) -> Break:
    """Make the break that is proposed, in place of any made before.

    If another break is proposed by now, nothing changes, and the refusal has what that
    is.
    """
    if await crud.get_break_category(session, category_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Break category not found.")

    if not await crud.is_break_made(session, category_id):
        response.status_code = http.HTTPStatus.CREATED
    try:
        await breaks_crud.make_break(
            session,
            category_id,
            team_ids=choice.team_ids,
            ties=choice.ties,
        )
    except TabbitBreakDrawnError as exc:
        raise RefusalError(BreakDrawn()) from exc
    except TabbitPreliminaryRoundUnfinishedError as exc:
        raise RefusalError(PreliminaryRoundUnfinished()) from exc
    except TabbitEarlierBreakNotMadeError as exc:
        raise RefusalError(EarlierBreakNotMade()) from exc
    except TabbitTooFewContendersError as exc:
        refusal = TooFewContenders(contender_count=exc.contender_count)
        raise RefusalError(refusal) from exc
    except TabbitBreakProposalOutOfDateError as exc:
        proposal = break_proposal_from_domain(exc.proposal)
        raise RefusalError(BreakProposalOutOfDate(proposal=proposal)) from exc
    except TabbitTeamInDrawnBreakError as exc:
        refusal = TeamInDrawnBreak(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    return await get_break(category_id, session)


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

    category_break = await breaks_crud.load_category_break(session, category_id)
    made = category_break.made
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
