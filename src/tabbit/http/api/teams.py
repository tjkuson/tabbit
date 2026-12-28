import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import team as crud
from tabbit.database.operations import withdrawal as withdrawal_crud
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.team import TabbitTeamInBreakError
from tabbit.database.operations.team import TabbitTeamInDrawError
from tabbit.database.operations.team import TabbitTeamNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.operations.withdrawal import TabbitDebateCannotBeMissedError
from tabbit.database.schemas import team as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.format_rules import TabbitNoSeededRoundsError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import TabbitEliminationRoundError
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import DebateCannotBeMissed
from tabbit.http.api.problems import EliminationRound
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import NoSeededRounds
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomShortage
from tabbit.http.api.problems import RoundNotFound
from tabbit.http.api.problems import TeamInBreak
from tabbit.http.api.problems import TeamInDraw
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import InTournament
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.team import Team
from tabbit.http.api.schemas.team import TeamCreate
from tabbit.http.api.schemas.team import TeamPatch
from tabbit.http.api.schemas.team import TeamWithdrawal

teams_router: Final = APIRouter(
    prefix="/teams",
    tags=[Tags.TEAM],
)


@teams_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        NameTaken,
        TournamentNotFound,
        NoSeededRounds,
    ),
)
async def create_team(
    request: Request,
    response: Response,
    team: TeamCreate,
    session: SessionDep,
) -> Team:
    team_create = db_schemas.TeamCreate(
        tournament_id=team.tournament_id,
        name=team.name,
        abbreviation=team.abbreviation,
        kind=team.kind,
        seeding_group=team.seeding_group,
    )
    try:
        db_team = await crud.create_team(session, team_create)
    except TabbitTeamNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    except TabbitNoSeededRoundsError as exc:
        raise RefusalError(NoSeededRounds()) from exc
    response.headers["Location"] = str(request.url_for("get_team", team_id=db_team.id))
    return Team.from_schema(db_team, withdrawal=None)


@teams_router.get(
    "/{team_id}",
    responses=not_found_response("team"),
)
async def get_team(
    team_id: PositiveInt64,
    session: SessionDep,
) -> Team:
    db_team = await crud.get_team(session, team_id)
    if db_team is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    withdrawal = await withdrawal_crud.get_withdrawal(session, team_id)
    return Team.from_schema(db_team, withdrawal)


@teams_router.delete(
    "/{team_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("team") | conflict_response(TeamInDraw, TeamInBreak),
)
async def delete_team(
    team_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_team(session, team_id)
    except TabbitTeamInDrawError as exc:
        raise RefusalError(TeamInDraw()) from exc
    except TabbitTeamInBreakError as exc:
        raise RefusalError(TeamInBreak()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")


@teams_router.patch(
    "/{team_id}",
    responses=not_found_response("team")
    | conflict_response(
        NameTaken,
        TeamInBreak,
        NoSeededRounds,
    ),
)
async def patch_team(
    team_id: PositiveInt64,
    team_patch: TeamPatch,
    session: SessionDep,
) -> Team:
    patch_data = team_patch.model_dump()
    db_patch = db_schemas.TeamPatch(**patch_data)
    try:
        db_team = await crud.patch_team(session, team_id, db_patch)
    except TabbitTeamNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTeamInBreakError as exc:
        raise RefusalError(TeamInBreak()) from exc
    except TabbitNoSeededRoundsError as exc:
        raise RefusalError(NoSeededRounds()) from exc
    if db_team is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    withdrawal = await withdrawal_crud.get_withdrawal(session, team_id)
    return Team.from_schema(db_team, withdrawal)


@teams_router.get("")
async def list_teams(
    query: Annotated[InTournament, Query()],
    session: SessionDep,
) -> list[Team]:
    db_teams = await crud.list_teams(session, query.tournament_id)
    withdrawals = await withdrawal_crud.list_withdrawals(session, query.tournament_id)
    return [
        Team.from_schema(db_team, withdrawals.get(db_team.id)) for db_team in db_teams
    ]


@teams_router.put(
    "/{team_id}/withdrawal",
    responses=not_found_response("team")
    | conflict_response(
        RoundNotFound,
        EliminationRound,
        LaterRoundDrawn,
        DebateCannotBeMissed,
        RoomShortage,
    )
    | {
        http.HTTPStatus.CREATED: {
            "model": TeamWithdrawal,
            "description": "The team had not withdrawn.",
        },
    },
)
async def put_withdrawal(
    team_id: PositiveInt64,
    withdrawal: TeamWithdrawal,
    response: Response,
    session: SessionDep,
) -> TeamWithdrawal:
    """Withdraw a team from its tournament, or change the first round that it misses."""
    if await withdrawal_crud.get_withdrawal(session, team_id) is None:
        response.status_code = http.HTTPStatus.CREATED
    try:
        saved = await withdrawal_crud.withdraw_team(
            session,
            team_id,
            withdrawal.round_id,
        )
    except TabbitRoundNotFoundError as exc:
        raise RefusalError(RoundNotFound()) from exc
    except TabbitEliminationRoundError as exc:
        raise RefusalError(EliminationRound()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitDebateCannotBeMissedError as exc:
        raise RefusalError(DebateCannotBeMissed()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    if saved is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.")

    return TeamWithdrawal(round_id=saved.round_id)


@teams_router.delete(
    "/{team_id}/withdrawal",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("withdrawal")
    | conflict_response(LaterRoundDrawn, RoomShortage),
)
async def delete_withdrawal(
    team_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Put a team back into its tournament."""
    try:
        deleted_id = await withdrawal_crud.delete_withdrawal(session, team_id)
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Withdrawal not found.")
