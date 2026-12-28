import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import judge as crud
from tabbit.database.operations import judge_score as score_crud
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.judge import TabbitJudgeOnDebateError
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import judge as db_schemas
from tabbit.database.session import SessionDep
from tabbit.http.api.created import created_response
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import InstitutionNotFound
from tabbit.http.api.problems import JudgeOnDebate
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import InTournament
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import Judge
from tabbit.http.api.schemas.judge import JudgeCreate
from tabbit.http.api.schemas.judge import JudgePatch
from tabbit.http.api.schemas.judge import ScoreAfterRound
from tabbit.http.api.schemas.judge import ScoreChange

judges_router: Final = APIRouter(
    prefix="/judges",
    tags=[Tags.JUDGE],
)


@judges_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=created_response()
    | conflict_response(
        TournamentNotFound,
        InstitutionNotFound,
    ),
)
async def create_judge(
    request: Request,
    response: Response,
    judge: JudgeCreate,
    session: SessionDep,
) -> Judge:
    judge_create = db_schemas.JudgeCreate(
        tournament_id=judge.tournament_id,
        institution_id=judge.institution_id,
        name=judge.name,
        highest_role=judge.highest_role,
        base_score=judge.base_score,
    )
    try:
        db_judge = await crud.create_judge(session, judge_create)
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    response.headers["Location"] = str(
        request.url_for("get_judge", judge_id=db_judge.id)
    )
    scores = await score_crud.list_latest_scores(session, db_judge.tournament_id)
    return Judge.from_schema(db_judge, scores[db_judge.id])


@judges_router.get(
    "/{judge_id}",
    responses=not_found_response("judge"),
)
async def get_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Judge:
    db_judge = await crud.get_judge(session, judge_id)
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    scores = await score_crud.list_latest_scores(session, db_judge.tournament_id)
    return Judge.from_schema(db_judge, scores[db_judge.id])


@judges_router.delete(
    "/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("judge") | conflict_response(JudgeOnDebate),
)
async def delete_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    try:
        deleted_id = await crud.delete_judge(session, judge_id)
    except TabbitJudgeOnDebateError as exc:
        raise RefusalError(JudgeOnDebate()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")


@judges_router.patch(
    "/{judge_id}",
    responses=not_found_response("judge")
    | conflict_response(
        InstitutionNotFound,
    ),
)
async def patch_judge(
    judge_id: PositiveInt64,
    judge_patch: JudgePatch,
    session: SessionDep,
) -> Judge:
    db_patch = db_schemas.JudgePatch(**judge_patch.model_dump())
    try:
        db_judge = await crud.patch_judge(session, judge_id, db_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise RefusalError(InstitutionNotFound()) from exc
    if db_judge is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    scores = await score_crud.list_latest_scores(session, db_judge.tournament_id)
    return Judge.from_schema(db_judge, scores[db_judge.id])


@judges_router.get("")
async def list_judges(
    query: Annotated[InTournament, Query()],
    session: SessionDep,
) -> list[Judge]:
    db_judges = await crud.list_judges(session, query.tournament_id)
    scores = await score_crud.list_latest_scores(session, query.tournament_id)
    return [Judge.from_schema(db_judge, scores[db_judge.id]) for db_judge in db_judges]


@judges_router.get(
    "/{judge_id}/score-changes",
    responses=not_found_response("judge"),
)
async def list_score_changes(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[ScoreChange]:
    """List the rounds after which a judge's score changed, in the order held.

    A judge has their base score until the first of them.
    """
    if await crud.get_judge(session, judge_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    changes = await score_crud.list_score_changes(session, judge_id)
    return [ScoreChange.model_validate(change) for change in changes]


@judges_router.put(
    "/{judge_id}/score-changes/{round_id}",
    responses=not_found_response("judge or round")
    | {
        http.HTTPStatus.CREATED: {
            "model": ScoreChange,
            "description": "The judge had no score change after the round.",
        },
    },
)
async def put_score_change(
    judge_id: PositiveInt64,
    round_id: PositiveInt64,
    score_after_round: ScoreAfterRound,
    response: Response,
    session: SessionDep,
) -> ScoreChange:
    """Give a judge a score after a round, which they keep until a later change."""
    if await crud.get_judge(session, judge_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    if await score_crud.get_score_change(session, judge_id, round_id) is None:
        response.status_code = http.HTTPStatus.CREATED
    change = db_schemas.ScoreChange(round_id=round_id, score=score_after_round.score)
    try:
        await score_crud.change_score_after_round(session, judge_id, change)
    except TabbitRoundNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.") from exc

    return ScoreChange.model_validate(change)


@judges_router.delete(
    "/{judge_id}/score-changes/{round_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("score change"),
)
async def delete_score_change(
    judge_id: PositiveInt64,
    round_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await score_crud.delete_score_change(session, judge_id, round_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Score change not found.")
