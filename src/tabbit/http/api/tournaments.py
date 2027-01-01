import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import judge_break as judge_break_crud
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import standings as standings_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.operations.draw_schedule import get_draw_schedule
from tabbit.database.operations.draw_schedule import list_draw_schedules
from tabbit.database.operations.room import TabbitRoomOrderError
from tabbit.database.operations.tournament import TabbitSlugTakenError
from tabbit.database.schemas import tournament as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.format_rules import TabbitNoRepliesError
from tabbit.debating.formats.australs import TabbitTotalsCannotDifferError
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.regulations import TabbitBallotCountInUseError
from tabbit.debating.regulations import TabbitBreakRuleInUseError
from tabbit.debating.regulations import TabbitDrawMethodInUseError
from tabbit.debating.regulations import TabbitGivenMarksNotAllowedError
from tabbit.debating.regulations import TabbitOtherFormatError
from tabbit.debating.speeches import SpeechKind
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BallotCountInUse
from tabbit.http.api.problems import BreakRuleInUse
from tabbit.http.api.problems import DrawMethodInUse
from tabbit.http.api.problems import GivenMarksNotAllowed
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import OtherFormat
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomOrderMismatch
from tabbit.http.api.problems import SlugTaken
from tabbit.http.api.problems import TotalsCannotDiffer
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.breaks import JudgeBreak
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.room import RoomOrder
from tabbit.http.api.schemas.standings import SpeakerStanding
from tabbit.http.api.schemas.standings import SpeakerStandingsQuery
from tabbit.http.api.schemas.standings import TeamStanding
from tabbit.http.api.schemas.standings import speaker_standing_from_domain
from tabbit.http.api.schemas.tournament import ListTournamentsQuery
from tabbit.http.api.schemas.tournament import Tournament
from tabbit.http.api.schemas.tournament import TournamentCreate
from tabbit.http.api.schemas.tournament import TournamentPatch

tournaments_router: Final = APIRouter(
    prefix="/tournaments",
    tags=[Tags.TOURNAMENT],
)


async def _with_draw_schedule(
    session: AsyncSession,
    tournament: db_schemas.Tournament,
) -> Tournament:
    schedule = await get_draw_schedule(session, tournament.id)
    return Tournament.from_schema(tournament, schedule)


@tournaments_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response() | conflict_response(SlugTaken),
)
async def create_tournament(
    request: Request,
    response: Response,
    tournament: TournamentCreate,
    session: SessionDep,
) -> Tournament:
    try:
        db_tournament = await crud.create_tournament(session, tournament.to_schema())
    except TabbitSlugTakenError as exc:
        raise RefusalError(SlugTaken()) from exc

    response.headers["Location"] = str(
        request.url_for("get_tournament", tournament_id=db_tournament.id)
    )
    return await _with_draw_schedule(session, db_tournament)


@tournaments_router.get(
    "/{tournament_id}",
    responses=not_found_response("tournament"),
)
async def get_tournament(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> Tournament:
    db_tournament = await crud.get_tournament(session, tournament_id)
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    return await _with_draw_schedule(session, db_tournament)


@tournaments_router.delete(
    "/{tournament_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament"),
)
async def delete_tournament(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await crud.delete_tournament(session, tournament_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")


@tournaments_router.patch(
    "/{tournament_id}",
    responses=not_found_response("tournament")
    | conflict_response(
        SlugTaken,
        OtherFormat,
        DrawMethodInUse,
        BallotCountInUse,
        TotalsCannotDiffer,
        GivenMarksNotAllowed,
        BreakRuleInUse,
    ),
)
async def patch_tournament(
    tournament_id: PositiveInt64,
    tournament_patch: TournamentPatch,
    session: SessionDep,
) -> Tournament:
    before = await crud.get_tournament(session, tournament_id)
    if before is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        db_patch = tournament_patch.to_schema(before.regulations)
        db_tournament = await crud.patch_tournament(session, tournament_id, db_patch)
    except TabbitSlugTakenError as exc:
        raise RefusalError(SlugTaken()) from exc
    except TabbitOtherFormatError as exc:
        raise RefusalError(OtherFormat()) from exc
    except TabbitDrawMethodInUseError as exc:
        raise RefusalError(DrawMethodInUse()) from exc
    except TabbitBallotCountInUseError as exc:
        raise RefusalError(BallotCountInUse()) from exc
    except TabbitTotalsCannotDifferError as exc:
        raise RefusalError(TotalsCannotDiffer()) from exc
    except TabbitGivenMarksNotAllowedError as exc:
        raise RefusalError(GivenMarksNotAllowed()) from exc
    except TabbitBreakRuleInUseError as exc:
        raise RefusalError(BreakRuleInUse()) from exc
    return await _with_draw_schedule(session, db_tournament)


@tournaments_router.get(
    "/{tournament_id}/team-standings",
    responses=not_found_response("tournament"),
)
async def list_team_standings(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[TeamStanding]:
    """Rank every team using the preliminary results saved so far.

    Each team's `scores` say what the tournament's format ranks teams by. A swing team
    is ranked with the others.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    standings = await standings_crud.list_team_standings(session, tournament_id)
    return [TeamStanding.from_domain(entry.standing) for entry in standings]


@tournaments_router.get(
    "/{tournament_id}/speaker-standings",
    responses=not_found_response("tournament"),
)
async def list_speaker_standings(
    tournament_id: PositiveInt64,
    query: Annotated[SpeakerStandingsQuery, Query()],
    session: SessionDep,
) -> list[SpeakerStanding]:
    """Rank speakers by their main speeches, using the preliminary results so far.

    British Parliamentary speakers are ranked by their total, and those of the other
    formats by their average. A WSDC speech given as a substitute does not count.
    Speakers who have given no speech that counts are left out, and so is everybody on
    a swing team.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    standings = await standings_crud.list_speaker_standings(
        session,
        tournament_id,
        SpeechKind.SUBSTANTIVE,
        query.tag_ids,
    )
    return [speaker_standing_from_domain(ranked.standing) for ranked in standings]


@tournaments_router.get(
    "/{tournament_id}/reply-standings",
    responses=not_found_response("tournament"),
)
async def list_reply_standings(
    tournament_id: PositiveInt64,
    query: Annotated[SpeakerStandingsQuery, Query()],
    session: SessionDep,
) -> list[SpeakerStanding]:
    """Rank speakers by the average score of their reply speeches."""
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        standings = await standings_crud.list_speaker_standings(
            session,
            tournament_id,
            SpeechKind.REPLY,
            query.tag_ids,
        )
    except TabbitNoRepliesError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "This tournament's format does not have reply speeches.",
        ) from exc
    return [speaker_standing_from_domain(ranked.standing) for ranked in standings]


@tournaments_router.get(
    "/{tournament_id}/conflicts",
    responses=not_found_response("tournament"),
)
async def list_conflicts(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[Conflict]:
    """List every conflict that a judge has with a speaker or with another judge.

    There is one for each reason, and a conflict between two judges is listed for
    each of them.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    conflicts = await conflict_crud.list_conflicts(session, tournament_id)
    return [conflict_from_domain(conflict) for conflict in conflicts]


@tournaments_router.put(
    "/{tournament_id}/room-order",
    responses=not_found_response("tournament")
    | conflict_response(
        RoomOrderMismatch,
    ),
)
async def put_room_order(
    tournament_id: PositiveInt64,
    order: RoomOrder,
    session: SessionDep,
) -> RoomOrder:
    """Change the order in which rounds use the tournament's rooms."""
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        await room_crud.order_rooms(session, tournament_id, order.room_ids)
    except TabbitRoomOrderError as exc:
        raise RefusalError(RoomOrderMismatch()) from exc
    return order


@tournaments_router.get("")
async def list_tournaments(
    query: Annotated[ListTournamentsQuery, Query()],
    session: SessionDep,
) -> list[Tournament]:
    db_tournaments = await crud.list_tournaments(session, slug=query.slug)
    schedules = await list_draw_schedules(session, db_tournaments)
    return [
        Tournament.from_schema(db_tournament, schedules[db_tournament.id])
        for db_tournament in db_tournaments
    ]


@tournaments_router.get(
    "/{tournament_id}/judge-break",
    responses=not_found_response("tournament"),
)
async def get_judge_break(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> JudgeBreak:
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    judges = await judge_break_crud.list_breaking_judges(session, tournament_id)
    return JudgeBreak(judge_ids=sorted(judge.id for judge in judges))


@tournaments_router.put(
    "/{tournament_id}/judge-break",
    responses=not_found_response("tournament") | conflict_response(JudgesNotFound),
)
async def put_judge_break(
    tournament_id: PositiveInt64,
    judge_break: JudgeBreak,
    session: SessionDep,
) -> JudgeBreak:
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        await judge_break_crud.set_judge_break(
            session,
            tournament_id,
            set(judge_break.judge_ids),
        )
    except TabbitJudgesNotFoundError as exc:
        refusal = JudgesNotFound(judge_ids=sorted(exc.judge_ids))
        raise RefusalError(refusal) from exc
    return await get_judge_break(tournament_id, session)
