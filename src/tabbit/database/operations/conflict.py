from typing import assert_never
from typing import final

from sqlalchemy import CompoundSelect
from sqlalchemy import Select
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import or_
from sqlalchemy import select
from sqlalchemy import union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.conflict_kind import is_conflict_kind_missing
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.institution import is_institution_missing
from tabbit.database.operations.judge import check_judges
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas.conflict import ConflictParties
from tabbit.database.schemas.conflict import JudgeAndInstitution
from tabbit.database.schemas.conflict import JudgeAndJudge
from tabbit.database.schemas.conflict import JudgeAndSpeaker
from tabbit.database.schemas.conflict import ListRecordedConflictsQuery
from tabbit.database.schemas.conflict import RecordedConflict
from tabbit.database.schemas.conflict import RecordedConflictCreate
from tabbit.database.schemas.conflict import SpeakerAndInstitution
from tabbit.database.schemas.conflict import SpeakerInstitutionConflict
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictsBetweenJudges
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgePool
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.exceptions import TabbitError


@final
class TabbitConflictAlreadyRecordedError(TabbitError):
    pass


async def list_conflicts(
    session: AsyncSession,
    tournament_id: int,
) -> list[Conflict]:
    pool = await load_judge_pool(session, tournament_id)
    institution_conflicts = selectinload(models.Speaker.institution_conflicts)
    speaker_models = await session.scalars(
        select(models.Speaker)
        .where(models.Speaker.tournament_id == tournament_id)
        .order_by(models.Speaker.id)
        .options(
            institution_conflicts.joinedload(models.SpeakerInstitutionConflict.kind),
        ),
    )
    speakers = [speaker_model.to_domain() for speaker_model in speaker_models]
    return [
        conflict
        for judge_id in pool.judges
        for conflict in pool.list_conflicts(judge_id, speakers, pool.judges)
    ]


async def load_judge_pool(session: AsyncSession, tournament_id: int) -> JudgePool:
    """Load a tournament's judges in order of ID, and what their conflicts depend on."""
    tournament_model = await session.get_one(models.Tournament, tournament_id)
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
    judges = [judge_model.to_domain() for judge_model in judge_models]
    recorded_between_judges = await _list_conflicts_between_judges(
        session,
        tournament_id,
    )
    return JudgePool(
        judges={judge.id: judge for judge in judges},
        recorded_between_judges=recorded_between_judges,
        same_institution_rule=tournament_model.same_institution_rule,
        panel_institution_rule=tournament_model.panel_institution_rule,
    )


async def _list_conflicts_between_judges(
    session: AsyncSession,
    tournament_id: int,
) -> ConflictsBetweenJudges:
    """Give the level of each conflict recorded between two judges in a tournament.

    The conflicts of two judges are in order of the kind's ID.
    """
    conflict_models = await session.scalars(
        select(models.JudgeJudgeConflict)
        .where(models.JudgeJudgeConflict.tournament_id == tournament_id)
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


async def list_speaker_institution_conflicts(
    session: AsyncSession,
    speaker_id: int,
) -> list[SpeakerInstitutionConflict]:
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
    return [conflict_model.to_details() for conflict_model in conflict_models]


async def record_conflict(
    session: AsyncSession,
    conflict_create: RecordedConflictCreate,
) -> RecordedConflict:
    """Record a conflict between two parties.

    Raises:
        TabbitJudgesNotFoundError: If a judge does not exist, or two judges are not in
            the same tournament.
        TabbitSpeakersNotFoundError: If the speaker does not exist, or is not in the
            judge's tournament.
        TabbitInstitutionNotFoundError: If the institution is not in the tournament.
        TabbitConflictKindNotFoundError: If the kind is not in the tournament.
        TabbitConflictAlreadyRecordedError: If the two parties have a conflict of the
            kind already.
    """
    between = conflict_create.between
    match between:
        case JudgeAndInstitution():
            tournament_id = await _tournament_of_judge(session, between.judge_id)
            await _check_institution(session, tournament_id, between.institution_id)
            conflict_model = models.JudgeInstitutionConflict(
                tournament_id=tournament_id,
                judge_id=between.judge_id,
                institution_id=between.institution_id,
                kind_id=conflict_create.kind_id,
            )
        case JudgeAndSpeaker():
            tournament_id = await _tournament_of_judge(session, between.judge_id)
            speaker_tournament_id = await _tournament_of_speaker(
                session,
                between.speaker_id,
            )
            if speaker_tournament_id != tournament_id:
                raise TabbitSpeakersNotFoundError({between.speaker_id})
            conflict_model = models.JudgeSpeakerConflict(
                tournament_id=tournament_id,
                judge_id=between.judge_id,
                speaker_id=between.speaker_id,
                kind_id=conflict_create.kind_id,
            )
        case SpeakerAndInstitution():
            tournament_id = await _tournament_of_speaker(session, between.speaker_id)
            await _check_institution(session, tournament_id, between.institution_id)
            conflict_model = models.SpeakerInstitutionConflict(
                tournament_id=tournament_id,
                speaker_id=between.speaker_id,
                institution_id=between.institution_id,
                kind_id=conflict_create.kind_id,
            )
        case JudgeAndJudge():
            first_judge_id, second_judge_id = sorted(between.judge_ids)
            tournament_id = await _tournament_of_judge(session, first_judge_id)
            await check_judges(session, tournament_id, [second_judge_id])
            conflict_model = models.JudgeJudgeConflict(
                tournament_id=tournament_id,
                first_judge_id=first_judge_id,
                second_judge_id=second_judge_id,
                kind_id=conflict_create.kind_id,
            )
        case _:  # pragma: no cover
            assert_never(between)
    if await is_conflict_kind_missing(session, tournament_id, conflict_create.kind_id):
        raise TabbitConflictKindNotFoundError

    is_recorded = await session.scalars(
        select(
            exists().where(
                models.RecordedConflict.id.in_(_select_ids(between)),
                models.RecordedConflict.kind_id == conflict_create.kind_id,
            ),
        ),
    )
    if is_recorded.one():
        raise TabbitConflictAlreadyRecordedError

    session.add(conflict_model)
    await session.flush()
    return conflict_model.to_schema()


async def get_recorded_conflict(
    session: AsyncSession,
    conflict_id: int,
) -> RecordedConflict | None:
    conflict_model = await session.get(models.RecordedConflict, conflict_id)
    if conflict_model is None:
        return None

    return conflict_model.to_schema()


async def list_recorded_conflicts(
    session: AsyncSession,
    query: ListRecordedConflictsQuery,
) -> list[RecordedConflict]:
    """List a tournament's recorded conflicts, in the order that they were recorded."""
    statement = (
        select(models.RecordedConflict)
        .where(models.RecordedConflict.tournament_id == query.tournament_id)
        .order_by(models.RecordedConflict.id)
    )
    if query.judge_id is not None:
        statement = statement.where(
            models.RecordedConflict.id.in_(_select_ids_of_judge(query.judge_id)),
        )
    if query.speaker_id is not None:
        statement = statement.where(
            models.RecordedConflict.id.in_(_select_ids_of_speaker(query.speaker_id)),
        )
    conflict_models = await session.scalars(statement)
    return [conflict_model.to_schema() for conflict_model in conflict_models]


async def remove_conflict(session: AsyncSession, conflict_id: int) -> int | None:
    return await session.scalar(
        delete(models.RecordedConflict)
        .where(models.RecordedConflict.id == conflict_id)
        .returning(models.RecordedConflict.id),
    )


async def _tournament_of_judge(session: AsyncSession, judge_id: int) -> int:
    judge_model = await session.get(models.Judge, judge_id)
    if judge_model is None:
        raise TabbitJudgesNotFoundError({judge_id})

    return judge_model.tournament_id


async def _tournament_of_speaker(session: AsyncSession, speaker_id: int) -> int:
    speaker_model = await session.get(models.Speaker, speaker_id)
    if speaker_model is None:
        raise TabbitSpeakersNotFoundError({speaker_id})

    return speaker_model.tournament_id


async def _check_institution(
    session: AsyncSession,
    tournament_id: int,
    institution_id: int,
) -> None:
    if await is_institution_missing(session, tournament_id, institution_id):
        raise TabbitInstitutionNotFoundError


def _select_ids(between: ConflictParties) -> Select[int]:
    """Select the conflicts, of any kind, between two parties."""
    match between:
        case JudgeAndInstitution():
            return select(models.JudgeInstitutionConflict.id).where(
                models.JudgeInstitutionConflict.judge_id == between.judge_id,
                models.JudgeInstitutionConflict.institution_id
                == between.institution_id,
            )
        case JudgeAndSpeaker():
            return select(models.JudgeSpeakerConflict.id).where(
                models.JudgeSpeakerConflict.judge_id == between.judge_id,
                models.JudgeSpeakerConflict.speaker_id == between.speaker_id,
            )
        case SpeakerAndInstitution():
            return select(models.SpeakerInstitutionConflict.id).where(
                models.SpeakerInstitutionConflict.speaker_id == between.speaker_id,
                models.SpeakerInstitutionConflict.institution_id
                == between.institution_id,
            )
        case JudgeAndJudge():
            return select(models.JudgeJudgeConflict.id).where(
                models.JudgeJudgeConflict.first_judge_id.in_(between.judge_ids),
                models.JudgeJudgeConflict.second_judge_id.in_(between.judge_ids),
            )
        case _:  # pragma: no cover
            assert_never(between)


def _select_ids_of_judge(judge_id: int) -> CompoundSelect[int]:
    return union(
        select(models.JudgeInstitutionConflict.id).where(
            models.JudgeInstitutionConflict.judge_id == judge_id,
        ),
        select(models.JudgeSpeakerConflict.id).where(
            models.JudgeSpeakerConflict.judge_id == judge_id,
        ),
        select(models.JudgeJudgeConflict.id).where(
            or_(
                models.JudgeJudgeConflict.first_judge_id == judge_id,
                models.JudgeJudgeConflict.second_judge_id == judge_id,
            ),
        ),
    )


def _select_ids_of_speaker(speaker_id: int) -> CompoundSelect[int]:
    return union(
        select(models.JudgeSpeakerConflict.id).where(
            models.JudgeSpeakerConflict.speaker_id == speaker_id,
        ),
        select(models.SpeakerInstitutionConflict.id).where(
            models.SpeakerInstitutionConflict.speaker_id == speaker_id,
        ),
    )
