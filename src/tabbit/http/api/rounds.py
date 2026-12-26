import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations import draw
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import judge_availability
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import room_allocation
from tabbit.database.operations import round as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import team_availability
from tabbit.database.operations.breaks import TabbitPreliminaryRoundUnfinishedError
from tabbit.database.operations.draw import TabbitRoundHasBallotsError
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.round import TabbitRoundInDrawnBreakError
from tabbit.database.operations.round import TabbitRoundSequenceTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import round as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import TabbitRoundUnfinishedError
from tabbit.debating.elimination import TabbitBreakRoundNotReadyError
from tabbit.debating.elimination import TabbitRoundWithoutCategoryError
from tabbit.debating.elimination import TabbitTeamInMultipleDebatesError
from tabbit.debating.power_pairing.seatings import TabbitTeamCountError
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rooms import TabbitRoomTakenError
from tabbit.debating.rooms import TabbitRoomUnavailableError
from tabbit.debating.rounds import TabbitEliminationRoundError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.rounds import TabbitRoundFinishedError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BreakRoundNotReady
from tabbit.http.api.problems import DebateHeld
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import EarlierRoundUnfinished
from tabbit.http.api.problems import EliminationRound
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import PreliminaryRoundUnfinished
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomShortage
from tabbit.http.api.problems import RoomTaken
from tabbit.http.api.problems import RoomUnavailable
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundFinished
from tabbit.http.api.problems import RoundHasBallots
from tabbit.http.api.problems import RoundHasJudges
from tabbit.http.api.problems import RoundInDrawnBreak
from tabbit.http.api.problems import RoundWithoutBreakCategory
from tabbit.http.api.problems import SequenceTaken
from tabbit.http.api.problems import TeamInMultipleDebates
from tabbit.http.api.problems import TeamsDoNotFillDebates
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.breaks import CategoryInRound
from tabbit.http.api.schemas.breaks import DrawnCategory
from tabbit.http.api.schemas.breaks import NotReadyCategory
from tabbit.http.api.schemas.breaks import planned_category_from_schema
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import debate_from_schema
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeAvailability
from tabbit.http.api.schemas.judge import JudgeAvailabilityChange
from tabbit.http.api.schemas.room import RoomAvailability
from tabbit.http.api.schemas.room import RoomAvailabilityChange
from tabbit.http.api.schemas.round import DebateMoves
from tabbit.http.api.schemas.round import ListRoundsQuery
from tabbit.http.api.schemas.round import Round
from tabbit.http.api.schemas.round import RoundCreate
from tabbit.http.api.schemas.round import RoundPatch
from tabbit.http.api.schemas.team import TeamAvailability
from tabbit.http.api.schemas.team import TeamAvailabilityChange

rounds_router: Final = APIRouter(
    prefix="/rounds",
    tags=[Tags.ROUND],
)


@rounds_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        SequenceTaken,
        LaterRoundDrawn,
        TournamentNotFound,
    ),
)
async def create_round(
    request: Request,
    response: Response,
    round_: RoundCreate,
    session: SessionDep,
) -> Round:
    """Create a round, with the same availability as the one before."""
    round_create = db_schemas.RoundCreate(
        tournament_id=round_.tournament_id,
        sequence=round_.sequence,
        name=round_.name,
        abbreviation=round_.abbreviation,
        kind=round_.kind,
        adjudication=round_.adjudication,
    )
    try:
        db_round = await crud.create_round(session, round_create)
    except TabbitRoundSequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_round", round_id=db_round.id)
    )
    return Round.model_validate(db_round)


@rounds_router.get(
    "/{round_id}",
    responses=not_found_response("round"),
)
async def get_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Round:
    db_round = await crud.get_round(session, round_id)
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return Round.model_validate(db_round)


@rounds_router.delete(
    "/{round_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        RoundInDrawnBreak,
    ),
)
async def delete_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_round(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundInDrawnBreakError as exc:
        raise RefusalError(RoundInDrawnBreak()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}",
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        SequenceTaken,
        LaterRoundDrawn,
    ),
)
async def patch_round(
    round_id: PositiveInt64,
    round_patch: RoundPatch,
    session: SessionDep,
) -> Round:
    """A round cannot move once it has debates, or to before a round that has them."""
    patch_data = round_patch.model_dump()
    db_patch = db_schemas.RoundPatch(**patch_data)
    try:
        db_round = await crud.patch_round(session, round_id, db_patch)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundSequenceTakenError as exc:
        raise RefusalError(SequenceTaken()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    if db_round is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return Round.model_validate(db_round)


@rounds_router.get("")
async def list_rounds(
    query: Annotated[ListRoundsQuery, Query()],
    session: SessionDep,
) -> list[Round]:
    db_query = db_schemas.ListRoundsQuery(**query.model_dump())
    db_rounds = await crud.list_rounds(session, db_query)
    return [Round.model_validate(db_round) for db_round in db_rounds]


@rounds_router.post(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.CREATED,
    responses=not_found_response("round")
    | conflict_response(
        RoundDrawn,
        EarlierRoundUnfinished,
        PreliminaryRoundUnfinished,
        RoundWithoutBreakCategory,
        BreakRoundNotReady,
        TeamInMultipleDebates,
        TeamsDoNotFillDebates,
        RoomShortage,
    ),
)
async def create_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[Debate]:
    """Draw a round's debates.

    A preliminary round has every available team, drawn using earlier results. An
    elimination round has the teams of each of its break categories, seated by lot.
    """
    try:
        db_debates = await draw.create_draw(session, round_id)
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitRoundUnfinishedError as exc:
        raise RefusalError(EarlierRoundUnfinished()) from exc
    except TabbitPreliminaryRoundUnfinishedError as exc:
        raise RefusalError(PreliminaryRoundUnfinished()) from exc
    except TabbitRoundWithoutCategoryError as exc:
        raise RefusalError(RoundWithoutBreakCategory()) from exc
    except TabbitBreakRoundNotReadyError as exc:
        not_ready = [
            NotReadyCategory(break_category_id=category_id, reason=reason)
            for category_id, reason in exc.not_ready.items()
        ]
        raise RefusalError(BreakRoundNotReady(not_ready=not_ready)) from exc
    except TabbitTeamInMultipleDebatesError as exc:
        refusal = TeamInMultipleDebates(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    except TabbitTeamCountError as exc:
        refusal = TeamsDoNotFillDebates(
            team_count=exc.team_count,
            teams_per_debate=exc.teams_per_debate,
        )
        raise RefusalError(refusal) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    if db_debates is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    return [debate_from_schema(db_debate) for db_debate in db_debates]


@rounds_router.delete(
    "/{round_id}/draw",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round")
    | conflict_response(
        RoundHasBallots,
        RoundHasJudges,
    ),
)
async def delete_draw(
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await draw.delete_draw(session, round_id)
    except TabbitRoundHasBallotsError as exc:
        raise RefusalError(RoundHasBallots()) from exc
    except TabbitRoundHasJudgesError as exc:
        raise RefusalError(RoundHasJudges()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")


@rounds_router.patch(
    "/{round_id}/draw/rooms",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response(
        DebatesNotInDraw,
        DebateHeld,
        RoomUnavailable,
        RoomTaken,
    ),
)
async def patch_debate_rooms(
    round_id: PositiveInt64,
    debate_moves: DebateMoves,
    session: SessionDep,
) -> None:
    """Move debates to other rooms, all at the same time."""
    if not await crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    try:
        await room_allocation.move_debates(session, round_id, debate_moves.to_domain())
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitDebateHeldError as exc:
        raise RefusalError(DebateHeld()) from exc
    except TabbitRoomUnavailableError as exc:
        raise RefusalError(RoomUnavailable()) from exc
    except TabbitRoomTakenError as exc:
        raise RefusalError(RoomTaken()) from exc


@rounds_router.get(
    "/{round_id}/teams",
    responses=not_found_response("round"),
)
async def list_team_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[TeamAvailability]:
    """List the tournament's teams, and whether each one can debate in the round.

    A drawn round has only the teams in its debates, and an undrawn elimination round
    has none.
    """
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await team_availability.list_team_availability(session, round_id)
    return [
        TeamAvailability(team_id=entry.team.id, is_available=entry.is_available)
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/teams/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or team")
    | conflict_response(
        RoundDrawn,
        EliminationRound,
    ),
)
async def put_team_availability(
    round_id: PositiveInt64,
    team_id: PositiveInt64,
    change: TeamAvailabilityChange,
    session: SessionDep,
) -> None:
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    team = await team_crud.get_team(session, team_id)
    if team is None or team.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    try:
        await team_availability.change_team_availability(
            session,
            [round_id],
            {team_id: change.is_available},
        )
    except TabbitEliminationRoundError as exc:
        raise RefusalError(EliminationRound()) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc


@rounds_router.get(
    "/{round_id}/rooms",
    responses=not_found_response("round"),
)
async def list_room_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[RoomAvailability]:
    """List the tournament's rooms, and whether the round can use each one."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await room_allocation.list_room_availability(session, round_id)
    return [
        RoomAvailability(room_id=entry.room.id, is_available=entry.is_available)
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/rooms/{room_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or room")
    | conflict_response(
        RoundFinished,
        RoomShortage,
    ),
)
async def put_room_availability(
    round_id: PositiveInt64,
    room_id: PositiveInt64,
    change: RoomAvailabilityChange,
    session: SessionDep,
) -> None:
    """Make a room available or unavailable for a round.

    If the round is drawn, a debate that has no ballot leaves a room that is no
    longer available.
    """
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    room = await room_crud.get_room(session, room_id)
    if room is None or room.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Room not found.")

    try:
        await room_allocation.change_room_availability(
            session,
            [round_id],
            {room_id: change.is_available},
        )
    except TabbitRoundFinishedError as exc:
        raise RefusalError(RoundFinished()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc


@rounds_router.get(
    "/{round_id}/break-categories",
    responses=not_found_response("round"),
)
async def list_categories_in_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[CategoryInRound]:
    """List the break categories that debate in a round, in order of sequence."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    drawn = await breaks_crud.list_debate_ids_by_category(session, round_id)
    if len(drawn) > 0:
        return [
            DrawnCategory(break_category_id=category_id, debate_ids=debate_ids)
            for category_id, debate_ids in drawn.items()
        ]

    planned = await breaks_crud.plan_round(session, round_id)
    return [planned_category_from_schema(entry) for entry in planned]


@rounds_router.get(
    "/{round_id}/judges",
    responses=not_found_response("round"),
)
async def list_judge_availability(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[JudgeAvailability]:
    """List the tournament's judges, and whether each one can judge in the round."""
    if await crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    availability = await judge_availability.list_judge_availability(session, round_id)
    return [
        JudgeAvailability(
            judge_id=entry.judge.id,
            availability=entry.availability,
            score=entry.score_in_round,
        )
        for entry in availability
    ]


@rounds_router.put(
    "/{round_id}/judges/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("round or judge")
    | conflict_response(
        RoundFinished,
    ),
)
async def put_judge_availability(
    round_id: PositiveInt64,
    judge_id: PositiveInt64,
    change: JudgeAvailabilityChange,
    session: SessionDep,
) -> None:
    round_ = await crud.get_round(session, round_id)
    if round_ is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")
    judge = await judge_crud.get_judge(session, judge_id)
    if judge is None or judge.tournament_id != round_.tournament_id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    try:
        await judge_availability.change_judge_availability(
            session,
            [round_id],
            {judge_id: change.is_available},
        )
    except TabbitRoundFinishedError as exc:
        raise RefusalError(RoundFinished()) from exc
