from typing import final

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.conflict_kind import is_conflict_kind_missing
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.institution import is_institution_missing
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas.conflict import SpeakerInstitutionConflict
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictsBetweenJudges
from tabbit.debating.judges import Judge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.judges import find_conflicts
from tabbit.exceptions import TabbitError


@final
class TabbitSameJudgeError(TabbitError):
    pass


async def list_conflicts(
    session: AsyncSession,
    tournament_id: int,
) -> list[Conflict]:
    """List every conflict that a judge has with a speaker or with another judge."""
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    judges = await list_judges_with_conflicts(session, tournament_id)
    between_judges = await list_conflicts_between_judges(session, tournament_id)
    institution_conflicts = selectinload(models.Speaker.institution_conflicts)
    speaker_models = await session.scalars(
        select(models.Speaker)
        .where(models.Speaker.tournament_id == tournament_id)
        .order_by(models.Speaker.id)
        .options(
            institution_conflicts.joinedload(models.SpeakerInstitutionConflict.kind),
        ),
    )
    return find_conflicts(
        judges,
        [speaker_model.to_domain() for speaker_model in speaker_models],
        between_judges,
        tournament_model.same_institution_rule,
        tournament_model.panel_institution_rule,
    )


async def list_judges_with_conflicts(
    session: AsyncSession,
    tournament_id: int,
) -> list[Judge]:
    """List a tournament's judges in order of ID, with the conflicts of each.

    A conflict between two judges belongs to both of them, so it is not here.
    """
    institution_conflicts = selectinload(models.Judge.institution_conflicts)
    speaker_conflicts = selectinload(models.Judge.speaker_conflicts)
    judge_models = await session.scalars(
        select(models.Judge)
        .where(models.Judge.tournament_id == tournament_id)
        .order_by(models.Judge.id)
        .options(
            institution_conflicts.joinedload(models.JudgeInstitutionConflict.kind),
            speaker_conflicts.joinedload(models.JudgeSpeakerConflict.kind),
        ),
    )
    return [judge_model.to_domain() for judge_model in judge_models]


async def list_conflicts_between_judges(
    session: AsyncSession,
    tournament_id: int,
) -> ConflictsBetweenJudges:
    """Give the level of each conflict recorded between two judges in a tournament.

    The conflicts of two judges are in order of the kind's ID.
    """
    conflict_models = await session.scalars(
        select(models.JudgeJudgeConflict)
        .join(models.JudgeJudgeConflict.first_judge)
        .where(models.Judge.tournament_id == tournament_id)
        .order_by(models.JudgeJudgeConflict.kind_id)
        .options(joinedload(models.JudgeJudgeConflict.kind)),
    )
    recorded: dict[frozenset[JudgeId], dict[JudgeJudgeConflict, ConflictLevel]] = {}
    for conflict_model in conflict_models:
        first = JudgeId(conflict_model.first_judge_id)
        second = JudgeId(conflict_model.second_judge_id)
        between_the_two = recorded.setdefault(frozenset({first, second}), {})
        between_the_two[conflict_model.to_domain()] = conflict_model.kind.level
    return recorded


async def record_judge_institution_conflict(
    session: AsyncSession,
    judge_id: int,
    institution_id: int,
    kind_id: int,
) -> int | None:
    """Record that a judge has this kind of conflict with an institution.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        TabbitInstitutionNotFoundError: If the institution is not in the judge's
            tournament.
        TabbitConflictKindNotFoundError: If the kind is not in the judge's tournament.
    """
    judge_model = await session.get_one(models.Judge, judge_id)
    tournament_id = judge_model.tournament_id
    if await is_institution_missing(session, tournament_id, institution_id):
        raise TabbitInstitutionNotFoundError
    if await is_conflict_kind_missing(session, tournament_id, kind_id):
        raise TabbitConflictKindNotFoundError

    return await session.scalar(
        insert(models.JudgeInstitutionConflict)
        .values(
            judge_id=judge_id,
            institution_id=institution_id,
            kind_id=kind_id,
            tournament_id=tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.JudgeInstitutionConflict.kind_id),
    )


async def record_judge_speaker_conflict(
    session: AsyncSession,
    judge_id: int,
    speaker_id: int,
    kind_id: int,
) -> int | None:
    """Record that a judge has this kind of conflict with a speaker.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        TabbitSpeakersNotFoundError: If the speaker is not in the judge's tournament.
        TabbitConflictKindNotFoundError: If the kind is not in the judge's tournament.
    """
    judge_model = await session.get_one(models.Judge, judge_id)
    tournament_id = judge_model.tournament_id
    speaker_model = await session.get(models.Speaker, speaker_id)
    if speaker_model is None or speaker_model.tournament_id != tournament_id:
        raise TabbitSpeakersNotFoundError({speaker_id})
    if await is_conflict_kind_missing(session, tournament_id, kind_id):
        raise TabbitConflictKindNotFoundError

    return await session.scalar(
        insert(models.JudgeSpeakerConflict)
        .values(
            judge_id=judge_id,
            speaker_id=speaker_id,
            kind_id=kind_id,
            tournament_id=tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.JudgeSpeakerConflict.kind_id),
    )


async def remove_judge_institution_conflict(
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
        delete(models.JudgeInstitutionConflict)
        .where(
            models.JudgeInstitutionConflict.judge_id == judge_id,
            models.JudgeInstitutionConflict.institution_id == institution_id,
            models.JudgeInstitutionConflict.kind_id == kind_id,
        )
        .returning(models.JudgeInstitutionConflict.kind_id),
    )


async def remove_judge_speaker_conflict(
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
        delete(models.JudgeSpeakerConflict)
        .where(
            models.JudgeSpeakerConflict.judge_id == judge_id,
            models.JudgeSpeakerConflict.speaker_id == speaker_id,
            models.JudgeSpeakerConflict.kind_id == kind_id,
        )
        .returning(models.JudgeSpeakerConflict.kind_id),
    )


async def list_speaker_institution_conflicts(
    session: AsyncSession,
    speaker_id: int,
) -> list[SpeakerInstitutionConflict]:
    """List the conflicts that were recorded between a speaker and institutions."""
    conflict_models = await session.scalars(
        select(models.SpeakerInstitutionConflict)
        .where(models.SpeakerInstitutionConflict.speaker_id == speaker_id)
        .order_by(
            models.SpeakerInstitutionConflict.institution_id,
            models.SpeakerInstitutionConflict.kind_id,
        )
        .options(
            joinedload(models.SpeakerInstitutionConflict.institution),
            joinedload(models.SpeakerInstitutionConflict.kind),
        ),
    )
    return [conflict_model.to_schema() for conflict_model in conflict_models]


async def record_speaker_institution_conflict(
    session: AsyncSession,
    speaker_id: int,
    institution_id: int,
    kind_id: int,
) -> int | None:
    """Record that a speaker has this kind of conflict with an institution.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        TabbitInstitutionNotFoundError: If the institution is not in the speaker's
            tournament.
        TabbitConflictKindNotFoundError: If the kind is not in the speaker's
            tournament.
    """
    speaker_model = await session.get_one(models.Speaker, speaker_id)
    tournament_id = speaker_model.tournament_id
    if await is_institution_missing(session, tournament_id, institution_id):
        raise TabbitInstitutionNotFoundError
    if await is_conflict_kind_missing(session, tournament_id, kind_id):
        raise TabbitConflictKindNotFoundError

    return await session.scalar(
        insert(models.SpeakerInstitutionConflict)
        .values(
            speaker_id=speaker_id,
            institution_id=institution_id,
            kind_id=kind_id,
            tournament_id=tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.SpeakerInstitutionConflict.kind_id),
    )


async def remove_speaker_institution_conflict(
    session: AsyncSession,
    speaker_id: int,
    institution_id: int,
    kind_id: int,
) -> int | None:
    """Remove one kind of conflict that a speaker has with an institution.

    Returns:
        The kind's ID if removed, None if there was no such conflict.
    """
    return await session.scalar(
        delete(models.SpeakerInstitutionConflict)
        .where(
            models.SpeakerInstitutionConflict.speaker_id == speaker_id,
            models.SpeakerInstitutionConflict.institution_id == institution_id,
            models.SpeakerInstitutionConflict.kind_id == kind_id,
        )
        .returning(models.SpeakerInstitutionConflict.kind_id),
    )


async def record_judge_judge_conflict(
    session: AsyncSession,
    judge_id: int,
    other_judge_id: int,
    kind_id: int,
) -> int | None:
    """Record that two judges have this kind of conflict with each other.

    It does not matter which of the two is given first.

    Returns:
        The kind's ID if recorded, None if it already was.

    Raises:
        TabbitSameJudgeError: If the two are the same judge.
        TabbitJudgesNotFoundError: If the other judge is not in the judge's
            tournament.
        TabbitConflictKindNotFoundError: If the kind is not in the judge's tournament.
    """
    if judge_id == other_judge_id:
        raise TabbitSameJudgeError

    judge_model = await session.get_one(models.Judge, judge_id)
    tournament_id = judge_model.tournament_id
    other_judge_model = await session.get(models.Judge, other_judge_id)
    if other_judge_model is None or other_judge_model.tournament_id != tournament_id:
        raise TabbitJudgesNotFoundError({other_judge_id})
    if await is_conflict_kind_missing(session, tournament_id, kind_id):
        raise TabbitConflictKindNotFoundError

    return await session.scalar(
        insert(models.JudgeJudgeConflict)
        .values(
            first_judge_id=min(judge_id, other_judge_id),
            second_judge_id=max(judge_id, other_judge_id),
            kind_id=kind_id,
            tournament_id=tournament_id,
        )
        .on_conflict_do_nothing()
        .returning(models.JudgeJudgeConflict.kind_id),
    )


async def remove_judge_judge_conflict(
    session: AsyncSession,
    judge_id: int,
    other_judge_id: int,
    kind_id: int,
) -> int | None:
    """Remove one kind of conflict that two judges have with each other.

    It does not matter which of the two is given first.

    Returns:
        The kind's ID if removed, None if there was no such conflict.
    """
    return await session.scalar(
        delete(models.JudgeJudgeConflict)
        .where(
            models.JudgeJudgeConflict.first_judge_id == min(judge_id, other_judge_id),
            models.JudgeJudgeConflict.second_judge_id == max(judge_id, other_judge_id),
            models.JudgeJudgeConflict.kind_id == kind_id,
        )
        .returning(models.JudgeJudgeConflict.kind_id),
    )
