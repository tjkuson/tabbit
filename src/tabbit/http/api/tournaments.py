import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import judge_break as judge_break_crud
from tabbit.database.operations import judge_score as judge_score_crud
from tabbit.database.operations import room as room_crud
from tabbit.database.operations import standings as standings_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.operations.room import TabbitRoomOrderError
from tabbit.database.operations.tournament import TabbitSlugTakenError
from tabbit.database.schemas import tournament as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomOrderMismatch
from tabbit.http.api.problems import SlugTaken
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.breaks import JudgeBreak
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import LatestScore
from tabbit.http.api.schemas.room import RoomOrder
from tabbit.http.api.schemas.standings import SpeakerStanding
from tabbit.http.api.schemas.standings import SpeakerStandingsQuery
from tabbit.http.api.schemas.standings import TeamStanding
from tabbit.http.api.schemas.tournament import ListTournamentsQuery
from tabbit.http.api.schemas.tournament import Slug
from tabbit.http.api.schemas.tournament import Tournament
from tabbit.http.api.schemas.tournament import TournamentCreate
from tabbit.http.api.schemas.tournament import TournamentPatch

tournaments_router: Final = APIRouter(
    prefix="/tournaments",
    tags=[Tags.TOURNAMENT],
)


@tournaments_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        SlugTaken,
    ),
)
async def create_tournament(
    request: Request,
    response: Response,
    tournament: TournamentCreate,
    session: SessionDep,
) -> Tournament:
    tournament_create = db_schemas.TournamentCreate(
        name=tournament.name,
        abbreviation=tournament.abbreviation,
        slug=tournament.slug,
        same_institution_rule=tournament.same_institution_rule,
        panel_institution_rule=tournament.panel_institution_rule,
    )
    try:
        db_tournament = await crud.create_tournament(session, tournament_create)
    except TabbitSlugTakenError as exc:
        raise RefusalError(SlugTaken()) from exc

    response.headers["Location"] = str(
        request.url_for("get_tournament", tournament_id=db_tournament.id)
    )
    return Tournament.model_validate(db_tournament)


@tournaments_router.get(
    "/by-slug/{slug}",
    responses=not_found_response("tournament"),
)
async def get_tournament_by_slug(
    slug: Slug,
    session: SessionDep,
) -> Tournament:
    db_tournament = await crud.get_tournament_by_slug(session, slug)
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    return Tournament.model_validate(db_tournament)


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

    return Tournament.model_validate(db_tournament)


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
    responses=not_found_response("tournament") | conflict_response(SlugTaken),
)
async def patch_tournament(
    tournament_id: PositiveInt64,
    tournament_patch: TournamentPatch,
    session: SessionDep,
) -> Tournament:
    patch_data = tournament_patch.model_dump()
    db_patch = db_schemas.TournamentPatch(**patch_data)
    try:
        db_tournament = await crud.patch_tournament(session, tournament_id, db_patch)
    except TabbitSlugTakenError as exc:
        raise RefusalError(SlugTaken()) from exc
    if db_tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    return Tournament.model_validate(db_tournament)


@tournaments_router.get(
    "/{tournament_id}/team-standings",
    responses=not_found_response("tournament"),
)
async def list_team_standings(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[TeamStanding]:
    """Rank every team using the preliminary ballots saved so far.

    Ties on team points are broken by speaker points, then firsts, then seconds,
    then draw strength.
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
    """Rank speakers by total points, using the preliminary ballots saved so far.

    If a speaker gives both of their team's speeches, only the better one counts.
    """
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    standings = await standings_crud.list_speaker_standings(
        session,
        tournament_id,
        query.tag_ids,
    )
    return [SpeakerStanding.from_domain(ranked.standing) for ranked in standings]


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


@tournaments_router.get(
    "/{tournament_id}/room-order",
    responses=not_found_response("tournament"),
)
async def get_room_order(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> RoomOrder:
    """Get the order in which rounds use the tournament's rooms."""
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    rooms = await room_crud.list_rooms_in_tournament(session, tournament_id)
    return RoomOrder(room_ids=[room.id for room in rooms])


@tournaments_router.put(
    "/{tournament_id}/room-order",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament")
    | conflict_response(
        RoomOrderMismatch,
    ),
)
async def put_room_order(
    tournament_id: PositiveInt64,
    order: RoomOrder,
    session: SessionDep,
) -> None:
    """Change the order in which rounds use the tournament's rooms."""
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        await room_crud.order_rooms(session, tournament_id, order.room_ids)
    except TabbitRoomOrderError as exc:
        raise RefusalError(RoomOrderMismatch()) from exc


@tournaments_router.get("")
async def list_tournaments(
    query: Annotated[ListTournamentsQuery, Query()],
    session: SessionDep,
) -> list[Tournament]:
    db_query = db_schemas.ListTournamentsQuery(**query.model_dump())
    db_tournaments = await crud.list_tournaments(session, db_query)
    return [
        Tournament.model_validate(db_tournament) for db_tournament in db_tournaments
    ]


@tournaments_router.get(
    "/{tournament_id}/judge-scores",
    responses=not_found_response("tournament"),
)
async def list_judge_scores(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[LatestScore]:
    """List the latest score of each judge, in order of judge ID."""
    if await crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    scores = await judge_score_crud.list_latest_scores(session, tournament_id)
    return [
        LatestScore(judge_id=judge_id, score=score)
        for judge_id, score in sorted(scores.items())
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
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament") | conflict_response(JudgesNotFound),
)
async def put_judge_break(
    tournament_id: PositiveInt64,
    judge_break: JudgeBreak,
    session: SessionDep,
) -> None:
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
