"""What only WSDC tournaments have."""

import http
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException

from tabbit.database.operations import tournament as tournament_crud
from tabbit.database.operations import wsdc_preliminary_draw
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.wsdc_preliminary_draw import TabbitNoDrawInAdvanceError
from tabbit.database.operations.wsdc_preliminary_draw import (
    TabbitNoPreliminaryRoundsError,
)
from tabbit.database.operations.wsdc_preliminary_draw import TabbitTeamsChangeError
from tabbit.database.session import SessionDep
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.teams import TabbitTeamsUnseededError
from tabbit.debating.turnout import TabbitTeamCountError
from tabbit.debating.wsdc import TabbitTooManyRoundsError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import LaterRoundDrawn
from tabbit.http.api.problems import NoDrawInAdvance
from tabbit.http.api.problems import NoPreliminaryRounds
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import RoomShortage
from tabbit.http.api.problems import RoundDrawn
from tabbit.http.api.problems import RoundHasJudges
from tabbit.http.api.problems import RoundHasResults
from tabbit.http.api.problems import TeamsChangeBetweenRounds
from tabbit.http.api.problems import TeamsDoNotFillDebates
from tabbit.http.api.problems import TeamsUnseeded
from tabbit.http.api.problems import TooManyRounds
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import debate_from_details
from tabbit.http.api.schemas.fields import PositiveInt64

wsdc_router: Final = APIRouter(tags=[Tags.WSDC])


@wsdc_router.post(
    "/tournaments/{tournament_id}/preliminary-draw",
    status_code=http.HTTPStatus.CREATED,
    responses=not_found_response("tournament")
    | conflict_response(
        NoDrawInAdvance,
        NoPreliminaryRounds,
        RoundDrawn,
        TeamsChangeBetweenRounds,
        TeamsDoNotFillDebates,
        TooManyRounds,
        TeamsUnseeded,
        RoomShortage,
    ),
)
async def create_preliminary_draw(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[Debate]:
    """Draw every preliminary round before the tournament starts.

    The tournament's regulations say whether it does this. No two teams meet twice,
    and the draw evens out the seeding groups that each team meets. There can be
    an odd number of teams only if there are as many rounds as teams, so that every
    team meets every other and misses one round.
    """
    if await tournament_crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        db_debates = await wsdc_preliminary_draw.create_preliminary_draw(
            session,
            tournament_id,
        )
    except TabbitNoDrawInAdvanceError as exc:
        raise RefusalError(NoDrawInAdvance()) from exc
    except TabbitNoPreliminaryRoundsError as exc:
        raise RefusalError(NoPreliminaryRounds()) from exc
    except TabbitRoundDrawnError as exc:
        raise RefusalError(RoundDrawn()) from exc
    except TabbitTeamsChangeError as exc:
        refusal = TeamsChangeBetweenRounds(team_ids=sorted(exc.team_ids))
        raise RefusalError(refusal) from exc
    except TabbitTeamCountError as exc:
        refusal = TeamsDoNotFillDebates(
            team_count=exc.team_count,
            teams_per_debate=exc.teams_per_debate,
        )
        raise RefusalError(refusal) from exc
    except TabbitTooManyRoundsError as exc:
        raise RefusalError(TooManyRounds(most=exc.most)) from exc
    except TabbitTeamsUnseededError as exc:
        raise RefusalError(TeamsUnseeded(team_ids=sorted(exc.team_ids))) from exc
    except TabbitRoomShortageError as exc:
        raise RefusalError(RoomShortage(missing_rooms=exc.missing_rooms)) from exc
    return [debate_from_details(db_debate) for db_debate in db_debates]


@wsdc_router.delete(
    "/tournaments/{tournament_id}/preliminary-draw",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament or draw")
    | conflict_response(
        NoDrawInAdvance,
        RoundHasResults,
        RoundHasJudges,
        LaterRoundDrawn,
    ),
)
async def delete_preliminary_draw(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete the draw of every preliminary round."""
    if await tournament_crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    try:
        deleted_id = await wsdc_preliminary_draw.delete_preliminary_draw(
            session,
            tournament_id,
        )
    except TabbitNoDrawInAdvanceError as exc:
        raise RefusalError(NoDrawInAdvance()) from exc
    except TabbitRoundHasResultsError as exc:
        raise RefusalError(RoundHasResults()) from exc
    except TabbitRoundHasJudgesError as exc:
        raise RefusalError(RoundHasJudges()) from exc
    except TabbitLaterRoundDrawnError as exc:
        raise RefusalError(LaterRoundDrawn()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")
