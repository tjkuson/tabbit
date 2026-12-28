import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import debate as crud
from tabbit.database.operations import toss as toss_crud
from tabbit.database.operations.toss import TabbitSidesDrawnError
from tabbit.database.schemas.debate import ListDebatesQuery as DBListDebatesQuery
from tabbit.database.session import SessionDep
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import DebateChanged
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SidesDrawn
from tabbit.http.api.problems import TeamsNotInDebate
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import ListDebatesQuery
from tabbit.http.api.schemas.debate import Toss
from tabbit.http.api.schemas.debate import debate_from_details
from tabbit.http.api.schemas.fields import PositiveInt64

debates_router: Final = APIRouter(
    prefix="/debates",
    tags=[Tags.DEBATE],
)


@debates_router.get(
    "/{debate_id}",
    responses=not_found_response("debate"),
)
async def get_debate(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> Debate:
    details = await crud.get_debate_details(session, debate_id)
    if details is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    return debate_from_details(details)


@debates_router.get("")
async def list_debates(
    query: Annotated[ListDebatesQuery, Query()],
    session: SessionDep,
) -> list[Debate]:
    db_query = DBListDebatesQuery(**query.model_dump())
    db_debates = await crud.list_debates(session, db_query)
    return [debate_from_details(details) for details in db_debates]


@debates_router.put(
    "/{debate_id}/toss",
    responses=not_found_response("debate")
    | conflict_response(SidesDrawn, TeamsNotInDebate, DebateChanged),
)
async def put_toss(
    debate_id: PositiveInt64,
    toss: Toss,
    session: SessionDep,
) -> Debate:
    """Record which team has which side in an elimination debate, or correct it.

    If the debate has a result, it stays with the teams that it is about.
    """
    details = await crud.get_debate_details(session, debate_id)
    if details is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    try:
        await toss_crud.record_toss(
            session,
            details,
            toss.first_team_id,
            revision=toss.revision,
        )
    except TabbitSidesDrawnError as exc:
        raise RefusalError(SidesDrawn()) from exc
    except TabbitTeamNotInDebateError as exc:
        raise RefusalError(TeamsNotInDebate()) from exc
    except TabbitDebateChangedError as exc:
        raise RefusalError(DebateChanged()) from exc
    return await get_debate(debate_id, session)
