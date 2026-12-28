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
from tabbit.database.operations.room import TabbitRoomOrderError
from tabbit.database.operations.tournament import TabbitSettingNotInFormatError
from tabbit.database.operations.tournament import TabbitSlugTakenError
from tabbit.database.operations.wsdc import TabbitBallotCountInUseError
from tabbit.database.operations.wsdc import TabbitDrawMethodInUseError
from tabbit.database.schemas import tournament as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.formats import TabbitNoRepliesError
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import BallotCountInUse
from tabbit.http.api.problems import DrawMethodInUse
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomOrderMismatch
from tabbit.http.api.problems import SettingNotInFormat
from tabbit.http.api.problems import SlugTaken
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
from tabbit.http.api.schemas.standings import speaker_standing_from_schema
from tabbit.http.api.schemas.standings import team_standing_from_schema
from tabbit.http.api.schemas.tournament import ListTournamentsQuery
from tabbit.http.api.schemas.tournament import Tournament
from tabbit.http.api.schemas.tournament import TournamentCreate
from tabbit.http.api.schemas.tournament import TournamentPatch
from tabbit.http.api.schemas.tournament import tournament_create_to_schema
from tabbit.http.api.schemas.tournament import tournament_from_schema

tournaments_router: Final = APIRouter(
    prefix="/tournaments",
    tags=[Tags.TOURNAMENT],
)


async def _with_draw_schedule(
    session: AsyncSession,
    tournament: db_schemas.Tournament,
) -> Tournament:
    schedule = await get_draw_schedule(session, tournament.id)
    return tournament_from_schema(tournament, schedule)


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
        db_tournament = await crud.create_tournament(
            session,
            tournament_create_to_schema(tournament),
        )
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
        SettingNotInFormat,
        DrawMethodInUse,
        BallotCountInUse,
    ),
)
async def patch_tournament(
    tournament_id: PositiveInt64,
    tournament_patch: TournamentPatch,
    session: SessionDep,
) -> Tournament:
    db_patch = tournament_patch.to_schema()
    try:
        db_tournament = await crud.patch_tournament(session, tournament_id, db_patch)
    except TabbitSlugTakenError as exc:
        raise RefusalError(SlugTaken()) from exc
    except TabbitSettingNotInFormatError as exc:
        raise RefusalError(SettingNotInFormat()) from exc
    except TabbitDrawMethodInUseError as exc:
        raise RefusalError(DrawMethodInUse()) from exc
    except TabbitBallotCountInUseError as exc:
        raise RefusalError(BallotCountInUse()) from exc
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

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

    British Parliamentary teams are ranked by team points, then speaker points, then
    firsts, then seconds, then draw strength. WSDC teams are ranked by wins, then
    ballots, counted as the tournament's `ballot_count` says, then average score. A
    swing team is ranked with the others.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    standings = await standings_crud.list_team_standings(session, tournament_id)
    return [team_standing_from_schema(entry.standing) for entry in standings]


@tournaments_router.get(
    "/{tournament_id}/speaker-standings",
    responses=not_found_response("tournament"),
)
async def list_speaker_standings(
    tournament_id: PositiveInt64,
    query: Annotated[SpeakerStandingsQuery, Query()],
    session: SessionDep,
) -> list[SpeakerStanding]:
    """Rank speakers, using the preliminary results saved so far.

    British Parliamentary speakers are ranked by total points. If one gives both of
    their team's speeches, only the better one counts. WSDC speakers are ranked by
    the average score of their substantive speeches, without any substitute speeches,
    and one who has given none is left out. Nobody on a swing team is ranked.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    standings = await standings_crud.list_speaker_standings(
        session,
        tournament_id,
        query.tag_ids,
    )
    return [speaker_standing_from_schema(ranked.standing) for ranked in standings]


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
        standings = await standings_crud.list_reply_standings(
            session,
            tournament_id,
            query.tag_ids,
        )
    except TabbitNoRepliesError as exc:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "This tournament's format does not have reply speeches.",
        ) from exc
    return [speaker_standing_from_schema(ranked.standing) for ranked in standings]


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
    return [
        await _with_draw_schedule(session, db_tournament)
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
