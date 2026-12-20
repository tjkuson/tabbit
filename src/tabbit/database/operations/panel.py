from collections.abc import Collection
from collections.abc import Mapping
from typing import assert_never

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.conflict import list_judges_with_conflicts
from tabbit.database.operations.judge import list_judges_in_tournament
from tabbit.database.schemas.judge import JudgePlace
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import InstitutionConflict
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SpeakerConflict
from tabbit.debating.panels import AcceptedConflict
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat


async def list_judge_places(session: AsyncSession, round_id: int) -> list[JudgePlace]:
    """List the tournament's judges in order of name, and where each is in a round."""
    round_model = await session.get_one(models.Round, round_id)
    panels = await _load_panels(session, round_model)
    all_judges = await list_judges_in_tournament(session, round_model.tournament_id)
    places = []
    for judge in all_judges:
        judge_id = JudgeId(judge.id)
        place = panels.place(judge_id)
        conflicts = panels.conflicts_in(judge_id, place)
        judge_place = JudgePlace(
            judge=judge,
            is_available=judge_id not in panels.unavailable,
            place=place,
            accepted_conflicts=[
                conflict for conflict in conflicts if panels.is_accepted(conflict)
            ],
            unaccepted_conflicts=[
                conflict for conflict in conflicts if not panels.is_accepted(conflict)
            ],
        )
        places.append(judge_place)
    return places


async def list_seats(session: AsyncSession, round_id: int) -> dict[JudgeId, Seat]:
    """List the seats that judges have in a round, by judge ID."""
    seat_rows = await session.execute(
        select(
            models.DebateJudge.judge_id,
            models.DebateJudge.debate_id,
            models.DebateJudge.role,
        ).where(models.DebateJudge.round_id == round_id),
    )
    return {
        JudgeId(judge_id): Seat(debate_id=DebateId(debate_id), role=role)
        for judge_id, debate_id, role in seat_rows
    }


async def count_debates_without_chair(session: AsyncSession, round_id: int) -> int:
    """Count a round's debates that are still to be held and have no chair."""
    has_chair = exists().where(
        models.DebateJudge.debate_id == models.Debate.id,
        models.DebateJudge.role == JudgeRole.CHAIR,
    )
    count = await session.scalars(
        select(func.count(models.Debate.id)).where(
            models.Debate.round_id == round_id,
            models.Debate.ballot_revision == 0,
            ~has_chair,
        ),
    )
    return count.one()


async def count_absent_judges(session: AsyncSession, round_id: int) -> int:
    """Count the judges on debates still to be held who are not available for them."""
    is_unavailable = exists().where(
        models.UnavailableJudge.round_id == models.DebateJudge.round_id,
        models.UnavailableJudge.judge_id == models.DebateJudge.judge_id,
    )
    count = await session.scalars(
        select(func.count(models.DebateJudge.judge_id))
        .join(models.Debate)
        .where(
            models.DebateJudge.round_id == round_id,
            models.Debate.ballot_revision == 0,
            is_unavailable,
        ),
    )
    return count.one()


async def move_judges(
    session: AsyncSession,
    round_id: int,
    moves: Mapping[JudgeId, Move],
) -> None:
    """Move judges between places in a round, all at the same time.

    A judge who changes role in a debate keeps their seat, and what was accepted
    for it. One who joins a debate has their conflicts with it accepted.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.
        moves: The move that each judge makes, by judge ID.

    Raises:
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
        TabbitOtherDrawError: If a judge would go to a debate that is not in the
            round.
        TabbitJudgesElsewhereError: If a judge is not where their move starts.
        TabbitChairTakenError: If a debate would have more than one chair.
        TabbitJudgesUnavailableError: If a judge who is not available would join a
            debate that has not been held.
        TabbitConflictsNotAcceptedError: If a judge would join a debate without
            every conflict that they have with it being accepted.
        TabbitConflictsNotFoundError: If a move accepts a conflict that the judge
            does not have with the debate that they would join.
    """
    round_model = await session.get_one(models.Round, round_id)
    panels = await _load_panels(session, round_model)
    panels.check_moves(moves)

    before = panels.seats
    after = panels.seats_after(moves)
    kept = {
        judge_id
        for judge_id in before.keys() & after.keys()
        if before[judge_id].debate_id == after[judge_id].debate_id
    }
    leaving = before.keys() - kept
    if len(leaving) > 0:
        await session.execute(
            delete(models.DebateJudge).where(
                models.DebateJudge.round_id == round_id,
                models.DebateJudge.judge_id.in_(leaving),
            ),
        )
    new_roles = {
        judge_id: after[judge_id].role
        for judge_id in kept
        if after[judge_id].role != before[judge_id].role
    }
    await _change_roles(session, round_id, new_roles)
    session.add_all(
        models.DebateJudge(
            debate_id=seat.debate_id,
            judge_id=judge_id,
            round_id=round_id,
            tournament_id=round_model.tournament_id,
            role=seat.role,
        )
        for judge_id, seat in after.items()
        if judge_id not in kept
    )
    await session.flush()

    joining = {
        judge_id: after[judge_id]
        for judge_id, move in moves.items()
        if move.joins_debate
    }
    for judge_id, seat in joining.items():
        conflicts = panels.conflicts_in(judge_id, seat)
        await _accept(session, round_model.tournament_id, seat.debate_id, conflicts)


async def accept_conflicts(
    session: AsyncSession,
    debate_id: DebateId,
    judge_id: JudgeId,
    accepting: Collection[AcceptedConflict],
) -> JudgeId | None:
    """Accept conflicts between a judge and speakers in a debate that they are on.

    One that is already accepted is accepted as it is now.

    Returns:
        The judge's ID if accepted, None if the judge is not on the debate.

    Raises:
        TabbitConflictsNotFoundError: If the judge does not have one of the
            conflicts with the debate.
    """
    round_id = await session.scalar(
        select(models.DebateJudge.round_id).where(
            models.DebateJudge.debate_id == debate_id,
            models.DebateJudge.judge_id == judge_id,
        ),
    )
    if round_id is None:
        return None

    round_model = await session.get_one(models.Round, round_id)
    panels = await _load_panels(session, round_model)
    panels.check_acceptance(judge_id, accepting)
    conflicts = [
        conflict
        for conflict in panels.conflicts_in(judge_id, panels.place(judge_id))
        if AcceptedConflict.of(conflict) in accepting
    ]
    await _accept(session, round_model.tournament_id, debate_id, conflicts)
    return judge_id


async def _load_panels(session: AsyncSession, round_model: models.Round) -> Panels:
    tournament_model = await session.get_one(
        models.Tournament,
        round_model.tournament_id,
    )
    judges = await list_judges_with_conflicts(session, round_model.tournament_id)
    unavailable_ids = await session.scalars(
        select(models.UnavailableJudge.judge_id).where(
            models.UnavailableJudge.round_id == round_model.id,
        ),
    )
    teams = selectinload(models.Debate.teams).joinedload(models.DebateTeam.team)
    debate_models = await session.scalars(
        select(models.Debate)
        .where(models.Debate.round_id == round_model.id)
        .options(teams.selectinload(models.Team.speakers)),
    )
    debates = {}
    for debate_model in debate_models:
        speakers = [
            speaker.to_domain()
            for debate_team in debate_model.teams
            for speaker in debate_team.team.speakers
        ]
        debates[DebateId(debate_model.id)] = JudgedDebate(
            speakers=speakers,
            has_ballot=debate_model.ballot_revision > 0,
        )
    seats = await list_seats(session, round_model.id)
    accepted = await _list_accepted(session, round_model.id)
    return Panels(
        judges={judge.id: judge for judge in judges},
        unavailable={JudgeId(judge_id) for judge_id in unavailable_ids},
        debates=debates,
        seats=seats,
        accepted=accepted,
        same_institution_rule=tournament_model.same_institution_rule,
    )


async def _list_accepted(
    session: AsyncSession,
    round_id: int,
) -> dict[JudgeId, list[AcceptedConflict]]:
    """List the conflicts that were accepted for each seat in a round, by judge ID."""
    accepted: dict[JudgeId, list[AcceptedConflict]] = {}
    same_institution = await session.execute(
        select(
            models.AcceptedSameInstitution.judge_id,
            models.AcceptedSameInstitution.speaker_id,
            models.AcceptedSameInstitution.institution_id,
            models.AcceptedSameInstitution.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, institution_id, level in same_institution:
        reason = SameInstitution(institution_id=institution_id)
        conflict = AcceptedConflict(speaker_id=speaker_id, reason=reason, level=level)
        accepted.setdefault(JudgeId(judge_id), []).append(conflict)

    institution_conflicts = await session.execute(
        select(
            models.AcceptedInstitutionConflict.judge_id,
            models.AcceptedInstitutionConflict.speaker_id,
            models.AcceptedInstitutionConflict.institution_id,
            models.AcceptedInstitutionConflict.kind_id,
            models.AcceptedInstitutionConflict.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, institution_id, kind_id, level in institution_conflicts:
        reason = InstitutionConflict(institution_id=institution_id, kind_id=kind_id)
        conflict = AcceptedConflict(speaker_id=speaker_id, reason=reason, level=level)
        accepted.setdefault(JudgeId(judge_id), []).append(conflict)

    speaker_conflicts = await session.execute(
        select(
            models.AcceptedSpeakerConflict.judge_id,
            models.AcceptedSpeakerConflict.speaker_id,
            models.AcceptedSpeakerConflict.kind_id,
            models.AcceptedSpeakerConflict.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, kind_id, level in speaker_conflicts:
        reason = SpeakerConflict(speaker_id=speaker_id, kind_id=kind_id)
        conflict = AcceptedConflict(speaker_id=speaker_id, reason=reason, level=level)
        accepted.setdefault(JudgeId(judge_id), []).append(conflict)

    return accepted


async def _change_roles(
    session: AsyncSession,
    round_id: int,
    roles: Mapping[JudgeId, JudgeRole],
) -> None:
    """Give judges new roles in the debates that they are on, by judge ID.

    SQLite checks that a debate has one chair after each row that it updates, so a
    chair who steps down does so before anyone becomes one.
    """
    stepping_down = {
        judge_id: role for judge_id, role in roles.items() if role != JudgeRole.CHAIR
    }
    stepping_up = {
        judge_id: role for judge_id, role in roles.items() if role == JudgeRole.CHAIR
    }
    for judge_id, role in (stepping_down | stepping_up).items():
        await session.execute(
            update(models.DebateJudge)
            .where(
                models.DebateJudge.round_id == round_id,
                models.DebateJudge.judge_id == judge_id,
            )
            .values(role=role),
        )


async def _accept(
    session: AsyncSession,
    tournament_id: int,
    debate_id: DebateId,
    conflicts: Collection[Conflict],
) -> None:
    """Record conflicts with a debate's speakers as accepted for seats on it.

    One that was accepted before is now accepted at the level that it has.
    """
    for conflict in conflicts:
        match conflict.reason:
            case SameInstitution(institution_id=institution_id):
                accepted = models.AcceptedSameInstitution(
                    debate_id=debate_id,
                    judge_id=conflict.judge_id,
                    speaker_id=conflict.speaker.id,
                    team_id=conflict.speaker.team_id,
                    tournament_id=tournament_id,
                    institution_id=institution_id,
                    level=conflict.level,
                )
            case InstitutionConflict(institution_id=institution_id, kind_id=kind_id):
                accepted = models.AcceptedInstitutionConflict(
                    debate_id=debate_id,
                    judge_id=conflict.judge_id,
                    speaker_id=conflict.speaker.id,
                    team_id=conflict.speaker.team_id,
                    institution_id=institution_id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case SpeakerConflict(kind_id=kind_id):
                accepted = models.AcceptedSpeakerConflict(
                    debate_id=debate_id,
                    judge_id=conflict.judge_id,
                    speaker_id=conflict.speaker.id,
                    team_id=conflict.speaker.team_id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        await session.merge(accepted)
    await session.flush()
