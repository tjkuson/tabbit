from typing import final

from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.interfaces import ORMOption

from tabbit.database import models
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.institution import is_institution_missing
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.judge import JudgeCreate
from tabbit.database.schemas.judge import JudgeDetails
from tabbit.database.schemas.judge import JudgePatch
from tabbit.database.schemas.judge import ListJudgesQuery
from tabbit.database.schemas.round import Round
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitJudgeOnDebateError(TabbitError):
    pass


async def create_judge(
    session: AsyncSession,
    judge_create: JudgeCreate,
) -> Judge:
    """Create a judge in the database.

    Args:
        session: The database session to use for the operation.
        judge_create: The judge creation data.

    Returns:
        The created judge.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitInstitutionNotFoundError: If the institution is not in the tournament.
    """
    tournament_model = await session.get(models.Tournament, judge_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await is_institution_missing(
        session,
        judge_create.tournament_id,
        judge_create.institution_id,
    ):
        raise TabbitInstitutionNotFoundError

    judge_model = models.Judge(
        tournament_id=judge_create.tournament_id,
        institution_id=judge_create.institution_id,
        name=judge_create.name,
        highest_role=judge_create.highest_role,
        base_score=judge_create.base_score,
    )
    session.add(judge_model)
    await session.flush()
    return judge_model.to_schema()


async def get_judge(
    session: AsyncSession,
    judge_id: int,
) -> Judge | None:
    """Get a judge via its ID.

    Args:
        session: The database session to use for the operation.
        judge_id: The ID of the judge to retrieve.

    Returns:
        The judge if found, None otherwise.
    """
    judge_model = await session.get(models.Judge, judge_id)
    if judge_model is None:
        return None
    else:
        return judge_model.to_schema()


async def delete_judge(
    session: AsyncSession,
    judge_id: int,
) -> int | None:
    """Delete a judge via its ID.

    Args:
        session: The database session to use for the operation.
        judge_id: The ID of the judge to delete.

    Returns:
        The judge ID if deleted, None if the judge was not found.

    Raises:
        TabbitJudgeOnDebateError: If the judge is on a debate.
    """
    judge_model = await session.get(models.Judge, judge_id)
    if judge_model is None:
        return None

    is_on_debate = await session.scalars(
        select(exists().where(models.DebateJudge.judge_id == judge_id)),
    )
    if is_on_debate.one():
        raise TabbitJudgeOnDebateError

    await session.delete(judge_model)
    await session.flush()
    return judge_id


async def list_rounds_judged(session: AsyncSession, judge_id: int) -> list[Round]:
    """List the rounds in which a judge is on a debate, in order."""
    round_models = await session.scalars(
        select(models.Round)
        .join(models.DebateJudge, models.DebateJudge.round_id == models.Round.id)
        .where(models.DebateJudge.judge_id == judge_id)
        .order_by(models.Round.sequence),
    )
    return [round_model.to_schema() for round_model in round_models]


async def patch_judge(
    session: AsyncSession,
    judge_id: int,
    judge_patch: JudgePatch,
) -> Judge | None:
    """Patch a judge.

    Args:
        session: The database session to use for the operation.
        judge_id: The ID of the judge to patch.
        judge_patch: The partial judge data to apply.

    Returns:
        The updated judge, None if no judge was found with the given ID.

    Raises:
        TabbitInstitutionNotFoundError: If the institution is not in the judge's
            tournament.
    """
    judge_model = await session.get(models.Judge, judge_id)
    if judge_model is None:
        return None

    if judge_patch.institution_id is not Unset:
        if await is_institution_missing(
            session,
            judge_model.tournament_id,
            judge_patch.institution_id,
        ):
            raise TabbitInstitutionNotFoundError
        judge_model.institution_id = judge_patch.institution_id
    if judge_patch.name is not Unset:
        judge_model.name = judge_patch.name
    if judge_patch.highest_role is not Unset:
        judge_model.highest_role = judge_patch.highest_role
    if judge_patch.base_score is not Unset:
        judge_model.base_score = judge_patch.base_score

    await session.flush()
    return judge_model.to_schema()


async def list_judges(
    session: AsyncSession,
    list_judges_query: ListJudgesQuery,
) -> list[Judge]:
    """List judges with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_judges_query: The query parameters.

    Returns:
        The list of judges matching the criteria.
    """
    query = (
        select(models.Judge)
        .order_by(models.Judge.id)
        .offset(list_judges_query.offset)
        .limit(list_judges_query.limit)
    )
    if list_judges_query.name is not None:
        query = query.filter(
            models.Judge.name.icontains(list_judges_query.name, autoescape=True)
        )
    if list_judges_query.tournament_id is not None:
        query = query.filter(
            models.Judge.tournament_id == list_judges_query.tournament_id
        )

    result = await session.execute(query)
    judges = result.scalars().all()
    return [judge.to_schema() for judge in judges]


async def list_judges_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[Judge]:
    """List a tournament's judges, in order of name."""
    judge_models = await session.scalars(
        select(models.Judge)
        .where(models.Judge.tournament_id == tournament_id)
        .order_by(func.lower(models.Judge.name), models.Judge.id),
    )
    return [judge_model.to_schema() for judge_model in judge_models]


async def get_judge_details(
    session: AsyncSession,
    judge_id: int,
) -> JudgeDetails | None:
    """Get a judge, their institution, and their recorded conflicts."""
    judge_model = await session.get(
        models.Judge,
        judge_id,
        options=_load_details(),
    )
    if judge_model is None:
        return None

    return judge_model.to_details()


async def list_judge_details(
    session: AsyncSession,
    tournament_id: int,
) -> list[JudgeDetails]:
    """List a tournament's judges and their recorded conflicts, in order of name."""
    judge_models = await session.scalars(
        select(models.Judge)
        .where(models.Judge.tournament_id == tournament_id)
        .order_by(func.lower(models.Judge.name), models.Judge.id)
        .options(*_load_details()),
    )
    return [judge_model.to_details() for judge_model in judge_models]


def _load_details() -> list[ORMOption]:
    institution_conflicts = selectinload(models.Judge.institution_conflicts)
    speaker_conflicts = selectinload(models.Judge.speaker_conflicts)
    speakers = speaker_conflicts.joinedload(models.JudgeSpeakerConflict.speaker)
    as_first = selectinload(models.Judge.judge_conflicts_as_first)
    as_second = selectinload(models.Judge.judge_conflicts_as_second)
    return [
        joinedload(models.Judge.institution),
        institution_conflicts.joinedload(models.JudgeInstitutionConflict.institution),
        institution_conflicts.joinedload(models.JudgeInstitutionConflict.kind),
        speakers.joinedload(models.Speaker.team),
        speaker_conflicts.joinedload(models.JudgeSpeakerConflict.kind),
        as_first.joinedload(models.JudgeJudgeConflict.second_judge),
        as_first.joinedload(models.JudgeJudgeConflict.kind),
        as_second.joinedload(models.JudgeJudgeConflict.first_judge),
        as_second.joinedload(models.JudgeJudgeConflict.kind),
    ]
