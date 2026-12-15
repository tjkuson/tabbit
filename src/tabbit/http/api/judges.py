import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from pydantic import MISSING

from tabbit.database.operations import judge as crud
from tabbit.database.schemas.judge import JudgeCreate as DBJudgeCreate
from tabbit.database.schemas.judge import ListJudgesQuery as DBListJudgesQuery
from tabbit.database.session import SessionDep
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import Judge
from tabbit.http.api.schemas.judge import JudgeCreate
from tabbit.http.api.schemas.judge import JudgeID
from tabbit.http.api.schemas.judge import JudgePatch
from tabbit.http.api.schemas.judge import ListJudgesQuery
from tabbit.sentinel import Unset

logger = logging.getLogger(__name__)

judges_router: Final = APIRouter(
    prefix="/judge",
    tags=[Tags.JUDGE],
)


@judges_router.post(
    "/create",
    responses=conflict_response("The tournament does not exist"),
)
async def create_judge(
    judge: JudgeCreate,
    session: SessionDep,
) -> JudgeID:
    """Create a judge."""
    db_judge = DBJudgeCreate(**judge.model_dump())
    judge_id = await crud.create_judge(session, db_judge)
    logger.info("Created judge.", extra={"judge_id": judge_id})
    return JudgeID(id=judge_id)


@judges_router.get(
    "/{judge_id}",
    responses=not_found_response("judge"),
)
async def get_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Judge:
    """Get a judge using its ID."""
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    logger.info("Got judge by ID.", extra={"judge_id": judge_id})
    return Judge.model_validate(db_judge)


@judges_router.delete(
    "/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("judge"),
)
async def delete_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing judge."""
    deleted_id = await crud.delete_judge(session, judge_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    logger.info("Deleted judge by ID.", extra={"judge_id": judge_id})


@judges_router.patch(
    "/{judge_id}",
    responses=not_found_response("judge"),
)
async def patch_judge(
    judge_id: PositiveInt64,
    judge_patch: JudgePatch,
    session: SessionDep,
) -> Judge:
    """Patch an existing judge."""
    name = Unset if judge_patch.name is MISSING else judge_patch.name
    db_judge = await crud.patch_judge(session, judge_id, name=name)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    logger.info(
        "Patched judge.",
        extra={"judge_patch": judge_patch},
    )
    return Judge.model_validate(db_judge)


@judges_router.get("/")
async def list_judges(
    query: Annotated[ListJudgesQuery, Query()],
    session: SessionDep,
) -> list[Judge]:
    """List judges with optional filtering and pagination."""
    db_query = DBListJudgesQuery(**query.model_dump())
    db_judges = await crud.list_judges(session, db_query)
    logger.info("Listed judges.", extra={"query": query})
    return [Judge.model_validate(db_judge) for db_judge in db_judges]
