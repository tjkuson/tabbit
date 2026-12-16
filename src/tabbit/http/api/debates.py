import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import debate as crud
from tabbit.database.schemas.debate import ListDebatesQuery as DBListDebatesQuery
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.debate import Debate
from tabbit.http.api.schemas.debate import ListDebatesQuery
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
    """Get a debate using its ID."""
    db_debate = await crud.get_debate(session, debate_id)
    if db_debate is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    return Debate.model_validate(db_debate)


@debates_router.get("")
async def list_debates(
    query: Annotated[ListDebatesQuery, Query()],
    session: SessionDep,
) -> list[Debate]:
    """List debates with optional filtering and pagination."""
    db_query = DBListDebatesQuery(**query.model_dump())
    db_debates = await crud.list_debates(session, db_query)
    return [Debate.model_validate(db_debate) for db_debate in db_debates]
