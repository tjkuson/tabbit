from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import Judge
from tabbit.debating.judges import find_conflicts


async def list_conflicts(
    session: AsyncSession,
    tournament_id: int,
) -> list[Conflict]:
    """List every conflict between a judge and a speaker in a tournament."""
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    judges = await list_judges_with_conflicts(session, tournament_id)
    speaker_models = await session.scalars(
        select(models.Speaker)
        .where(models.Speaker.tournament_id == tournament_id)
        .order_by(models.Speaker.id),
    )
    return find_conflicts(
        judges,
        [speaker_model.to_domain() for speaker_model in speaker_models],
        tournament_model.same_institution_rule,
    )


async def list_judges_with_conflicts(
    session: AsyncSession,
    tournament_id: int,
) -> list[Judge]:
    """List a tournament's judges with their recorded conflicts, in order of ID."""
    institution_conflicts = selectinload(models.Judge.institution_conflicts)
    speaker_conflicts = selectinload(models.Judge.speaker_conflicts)
    judge_models = await session.scalars(
        select(models.Judge)
        .where(models.Judge.tournament_id == tournament_id)
        .order_by(models.Judge.id)
        .options(
            institution_conflicts.joinedload(models.InstitutionConflict.kind),
            speaker_conflicts.joinedload(models.SpeakerConflict.kind),
        ),
    )
    return [judge_model.to_domain() for judge_model in judge_models]


async def record_institution_conflict(
    session: AsyncSession,
    judge_id: int,
    institution_id: int,
    kind_id: int,
) -> int | None:
    """Record that a judge has this kind of conflict with an institution.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        sqlalchemy.exc.IntegrityError: If the institution or the kind is not in the
            judge's tournament.
    """
    judge_model = await session.get_one(models.Judge, judge_id)
    return await session.scalar(
        insert(models.InstitutionConflict)
        .values(
            judge_id=judge_id,
            institution_id=institution_id,
            kind_id=kind_id,
            tournament_id=judge_model.tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.InstitutionConflict.kind_id),
    )


async def record_speaker_conflict(
    session: AsyncSession,
    judge_id: int,
    speaker_id: int,
    kind_id: int,
) -> int | None:
    """Record that a judge has this kind of conflict with a speaker.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        sqlalchemy.exc.IntegrityError: If the speaker or the kind is not in the
            judge's tournament.
    """
    judge_model = await session.get_one(models.Judge, judge_id)
    return await session.scalar(
        insert(models.SpeakerConflict)
        .values(
            judge_id=judge_id,
            speaker_id=speaker_id,
            kind_id=kind_id,
            tournament_id=judge_model.tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.SpeakerConflict.kind_id),
    )


async def remove_institution_conflict(
    session: AsyncSession,
    judge_id: int,
    institution_id: int,
    kind_id: int,
) -> int | None:
    """Remove one kind of conflict that a judge has with an institution.

    Returns:
        The kind's ID if removed, None if there was no such conflict.
    """
    return await session.scalar(
        delete(models.InstitutionConflict)
        .where(
            models.InstitutionConflict.judge_id == judge_id,
            models.InstitutionConflict.institution_id == institution_id,
            models.InstitutionConflict.kind_id == kind_id,
        )
        .returning(models.InstitutionConflict.kind_id),
    )


async def remove_speaker_conflict(
    session: AsyncSession,
    judge_id: int,
    speaker_id: int,
    kind_id: int,
) -> int | None:
    """Remove one kind of conflict that a judge has with a speaker.

    Returns:
        The kind's ID if removed, None if there was no such conflict.
    """
    return await session.scalar(
        delete(models.SpeakerConflict)
        .where(
            models.SpeakerConflict.judge_id == judge_id,
            models.SpeakerConflict.speaker_id == speaker_id,
            models.SpeakerConflict.kind_id == kind_id,
        )
        .returning(models.SpeakerConflict.kind_id),
    )
