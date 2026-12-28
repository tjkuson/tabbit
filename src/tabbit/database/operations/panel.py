from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from operator import attrgetter
from typing import assert_never

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.conflict import load_judge_pool
from tabbit.database.operations.debate import list_debate_statuses
from tabbit.database.operations.feedback import list_judges_with_feedback
from tabbit.database.operations.judge_availability import list_judge_availability
from tabbit.database.operations.judge_availability import list_judge_ids_missing_round
from tabbit.database.operations.judge_availability import misses_round
from tabbit.database.operations.revision import record_change
from tabbit.database.schemas.judge import JudgePlace
from tabbit.database.schemas.judge import RoundPanels
from tabbit.debating.ballots import NoCastingVote
from tabbit.debating.judges import AcceptedConflict
from tabbit.debating.judges import Conflict
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import ConflictWithJudge
from tabbit.debating.judges import ConflictWithSpeaker
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeInstitutionConflict
from tabbit.debating.judges import JudgeJudgeConflict
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import JudgeSpeakerConflict
from tabbit.debating.judges import ReasonWithJudge
from tabbit.debating.judges import ReasonWithSpeaker
from tabbit.debating.judges import SameInstitution
from tabbit.debating.judges import SharedInstitution
from tabbit.debating.judges import SpeakerInstitutionConflict
from tabbit.debating.panels import Acceptances
from tabbit.debating.panels import Attendance
from tabbit.debating.panels import JudgedDebate
from tabbit.debating.panels import Move
from tabbit.debating.panels import Panels
from tabbit.debating.panels import Seat
from tabbit.debating.rounds import DebateId


async def list_judge_places(
    session: AsyncSession,
    round_id: int,
) -> Sequence[JudgePlace]:
    """List the tournament's judges as `get_round_panels` does."""
    round_panels = await get_round_panels(session, round_id)
    return round_panels.places


async def get_round_panels(session: AsyncSession, round_id: int) -> RoundPanels:
    """List the tournament's judges in order of name, and where each is in a round.

    A judge's conflicts are with speakers in order of ID, and then with other
    judges in order of ID.
    """
    round_model = await session.get_one(models.Round, round_id)
    panels = await load_panels(session, round_model)
    availability = await list_judge_availability(session, round_id)
    places = []
    for entry in availability:
        judge_id = JudgeId(entry.judge.id)
        conflicts = panels.conflicts_in(judge_id, panels.seats)
        judge_place = JudgePlace(
            judge=entry.judge,
            availability=entry.availability,
            score_in_round=entry.score_in_round,
            place=panels.place(judge_id),
            is_free=panels.is_free(judge_id),
            other_roles=panels.roles_to_change_to(judge_id),
            has_given_ballot=panels.has_given_ballot(judge_id),
            accepted_conflicts=[
                conflict for conflict in conflicts if panels.acceptances.cover(conflict)
            ],
            unaccepted_conflicts=[
                conflict
                for conflict in conflicts
                if not panels.acceptances.cover(conflict)
            ],
        )
        places.append(judge_place)
    return RoundPanels(
        places=places,
        roles_to_join={
            debate_id: panels.roles_to_join(debate_id) for debate_id in panels.debates
        },
    )


async def list_seats(session: AsyncSession, round_id: int) -> dict[JudgeId, Seat]:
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
            ~models.is_decided(),
            ~has_chair,
        ),
    )
    return count.one()


async def list_panels_with_places_left(
    session: AsyncSession,
    round_id: int,
) -> dict[DebateId, int]:
    """Count the judges with a vote on each panel that needs more of them.

    It has only the debates that are still to be held, and that have a chair.
    """
    round_model = await session.get_one(models.Round, round_id)
    is_chair = models.DebateJudge.role == JudgeRole.CHAIR
    rows = await session.execute(
        select(models.DebateJudge.debate_id, func.count())
        .join(models.Debate)
        .where(
            models.DebateJudge.round_id == round_id,
            models.DebateJudge.role.in_([role for role in JudgeRole if role.has_vote]),
            ~models.is_decided(),
        )
        .group_by(models.DebateJudge.debate_id)
        .having(func.count().filter(is_chair) == 1),
    )
    sizes = round_model.format.rules.panel_sizes
    return {
        DebateId(debate_id): judge_count
        for debate_id, judge_count in rows
        if judge_count
        != sizes.with_room_for(judge_count, smallest=round_model.smallest_panel)
    }


async def count_absent_judges(session: AsyncSession, round_id: int) -> int:
    """Count the judges on debates still to be held who are not available for them."""
    count = await session.scalars(
        select(func.count(models.DebateJudge.judge_id))
        .join(models.Debate)
        .join(models.Round, models.Round.id == models.DebateJudge.round_id)
        .join(models.Judge, models.Judge.id == models.DebateJudge.judge_id)
        .where(
            models.DebateJudge.round_id == round_id,
            ~models.is_decided(),
            misses_round(),
        ),
    )
    return count.one()


async def count_debates_with_unaccepted_conflicts(
    session: AsyncSession,
    round_id: int,
) -> int:
    """Count a round's debates still to be held where a conflict is not accepted."""
    round_model = await session.get_one(models.Round, round_id)
    panels = await load_panels(session, round_model)
    return len(panels.debates_with_unaccepted_conflicts())


async def move_judges(
    session: AsyncSession,
    round_id: int,
    moves: Mapping[JudgeId, Move],
) -> None:
    """Move judges between places in a round, all at the same time.

    A judge who changes role in a debate keeps their seat, and what was accepted
    for it. One who joins a debate has their conflicts with it accepted.

    Raises:
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
        TabbitOtherDrawError: If a judge would go to a debate that is not in the
            round.
        TabbitJudgesElsewhereError: If a judge is not where their move starts.
        TabbitJudgesHaveFeedbackError: If a judge would leave a debate in which
            they have given or received feedback.
        TabbitJudgesHaveBallotsError: If a judge would lose their vote in a debate
            for which they have given a ballot, or the chair of one that they settled.
        TabbitBallotsEnteredError: If a judge would get a vote in a debate that was
            decided by ballots from a panel without them.
        TabbitChairTakenError: If a debate would have more than one chair.
        TabbitTeamWithdrewError: If a judge would join a forfeited debate.
        TabbitJudgesUnavailableError: If a judge who is not available would join a
            debate that has not been held.
        TabbitConflictsNotAcceptedError: If a judge would join a debate without
            every conflict that they have with it being accepted.
        TabbitConflictsNotFoundError: If a move accepts a conflict that the judge
            does not have with the debate that they would join.
    """
    round_model = await session.get_one(models.Round, round_id)
    panels = await load_panels(session, round_model)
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

    if round_model.format.rules.chair_settles_level_votes:
        for debate_id in panels.debates_with_another_chair(after):
            await record_change(session, debate_id)

    joining = [judge_id for judge_id, move in moves.items() if move.joins_debate]
    for judge_id in joining:
        conflicts = panels.conflicts_in(judge_id, after)
        debate_id = after[judge_id].debate_id
        await _accept(session, round_model.tournament_id, debate_id, conflicts)


async def accept_conflicts(
    session: AsyncSession,
    debate_id: DebateId,
    judge_id: JudgeId,
    accepting: Collection[AcceptedConflict],
) -> JudgePlace | None:
    """Accept conflicts that a judge has with speakers or judges in their debate.

    One that is already accepted is accepted as it is now.

    Returns:
        Where the judge is if accepted, None if the judge is not on the debate.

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
    panels = await load_panels(session, round_model)
    panels.check_acceptance(judge_id, accepting)
    conflicts = [
        conflict
        for conflict in panels.conflicts_in(judge_id, panels.seats)
        if conflict.as_accepted() in accepting
    ]
    await _accept(session, round_model.tournament_id, debate_id, conflicts)
    places = await list_judge_places(session, round_id)
    [judge_place] = [place for place in places if place.judge.id == judge_id]
    return judge_place


async def load_panels(session: AsyncSession, round_model: models.Round) -> Panels:
    """Load where a round's judges are, and what decides where they can go."""
    pool = await load_judge_pool(session, round_model.tournament_id)
    unavailable_ids = await list_judge_ids_missing_round(session, round_model.id)
    teams = selectinload(models.Debate.teams).joinedload(models.DebateTeam.team)
    team_speakers = teams.selectinload(models.Team.speakers)
    institution_conflicts = team_speakers.selectinload(
        models.Speaker.institution_conflicts,
    )
    debate_models = await session.scalars(
        select(models.Debate)
        .where(models.Debate.round_id == round_model.id)
        .options(
            institution_conflicts.joinedload(models.SpeakerInstitutionConflict.kind),
        ),
    )
    statuses = await list_debate_statuses(session, round_model.id)
    panel_rows = await session.execute(
        select(
            models.PanelMember.debate_id,
            models.PanelMember.judge_id,
            models.PanelMember.attendance,
        )
        .join(models.Debate, models.Debate.id == models.PanelMember.debate_id)
        .where(models.Debate.round_id == round_model.id),
    )
    attendances: dict[int, dict[JudgeId, Attendance]] = {}
    for debate_id, judge_id, attendance in panel_rows:
        attendances.setdefault(debate_id, {})[JudgeId(judge_id)] = attendance
    settled_by = await _list_chairs_who_settled(session, round_model)
    debates = {}
    for debate_model in debate_models:
        speaker_models = [
            speaker_model
            for debate_team in debate_model.teams
            for speaker_model in debate_team.team.speakers
        ]
        in_order_of_id = sorted(speaker_models, key=attrgetter("id"))
        debate_id = DebateId(debate_model.id)
        debates[debate_id] = JudgedDebate(
            team_ids=[debate_team.team_id for debate_team in debate_model.teams],
            speakers=[speaker_model.to_domain() for speaker_model in in_order_of_id],
            status=statuses[debate_id],
            panel=attendances.get(debate_id, {}),
            settled_by=settled_by.get(debate_id, NoCastingVote),
        )
    seats = await list_seats(session, round_model.id)
    with_feedback = await list_judges_with_feedback(session, round_model.id)
    accepted_with_speakers = await _list_accepted_with_speakers(
        session,
        round_model.id,
    )
    accepted_between_judges = await _list_accepted_between_judges(
        session,
        round_model.id,
    )
    return Panels(
        pool=pool,
        unavailable={JudgeId(judge_id) for judge_id in unavailable_ids},
        debates=debates,
        seats=seats,
        acceptances=Acceptances(
            with_speakers=accepted_with_speakers,
            between_judges=accepted_between_judges,
        ),
        with_feedback=with_feedback,
    )


async def _list_chairs_who_settled(
    session: AsyncSession,
    round_model: models.Round,
) -> dict[DebateId, JudgeId]:
    """Give the chair of each debate that a chair settled, as the votes were level."""
    if not round_model.format.rules.chair_settles_level_votes:
        return {}

    rows = await session.execute(
        select(models.Ballot.debate_id, models.Ballot.judge_id)
        .join(models.Debate, models.Debate.id == models.Ballot.debate_id)
        .where(
            models.Debate.round_id == round_model.id,
            models.Ballot.has_casting_vote,
        ),
    )
    return {DebateId(debate_id): JudgeId(judge_id) for debate_id, judge_id in rows}


async def _list_accepted_with_speakers(
    session: AsyncSession,
    round_id: int,
) -> dict[tuple[JudgeId, int, ReasonWithSpeaker], ConflictLevel]:
    """Give the level at which each conflict with a speaker was accepted in a round."""
    accepted: dict[tuple[JudgeId, int, ReasonWithSpeaker], ConflictLevel] = {}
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
        accepted[JudgeId(judge_id), speaker_id, reason] = level

    judge_institution = await session.execute(
        select(
            models.AcceptedJudgeInstitutionConflict.judge_id,
            models.AcceptedJudgeInstitutionConflict.speaker_id,
            models.AcceptedJudgeInstitutionConflict.institution_id,
            models.AcceptedJudgeInstitutionConflict.kind_id,
            models.AcceptedJudgeInstitutionConflict.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, institution_id, kind_id, level in judge_institution:
        reason = JudgeInstitutionConflict(
            institution_id=institution_id,
            kind_id=kind_id,
        )
        accepted[JudgeId(judge_id), speaker_id, reason] = level

    judge_speaker = await session.execute(
        select(
            models.AcceptedJudgeSpeakerConflict.judge_id,
            models.AcceptedJudgeSpeakerConflict.speaker_id,
            models.AcceptedJudgeSpeakerConflict.kind_id,
            models.AcceptedJudgeSpeakerConflict.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, kind_id, level in judge_speaker:
        reason = JudgeSpeakerConflict(kind_id=kind_id)
        accepted[JudgeId(judge_id), speaker_id, reason] = level

    speaker_institution = await session.execute(
        select(
            models.AcceptedSpeakerInstitutionConflict.judge_id,
            models.AcceptedSpeakerInstitutionConflict.speaker_id,
            models.AcceptedSpeakerInstitutionConflict.institution_id,
            models.AcceptedSpeakerInstitutionConflict.kind_id,
            models.AcceptedSpeakerInstitutionConflict.level,
        )
        .join(models.DebateJudge)
        .where(models.DebateJudge.round_id == round_id),
    )
    for judge_id, speaker_id, institution_id, kind_id, level in speaker_institution:
        reason = SpeakerInstitutionConflict(
            institution_id=institution_id,
            kind_id=kind_id,
        )
        accepted[JudgeId(judge_id), speaker_id, reason] = level

    return accepted


async def _list_accepted_between_judges(
    session: AsyncSession,
    round_id: int,
) -> dict[tuple[frozenset[JudgeId], ReasonWithJudge], ConflictLevel]:
    """Give the level at which each conflict between judges was accepted in a round."""
    accepted: dict[tuple[frozenset[JudgeId], ReasonWithJudge], ConflictLevel] = {}
    judge_judge = await session.execute(
        select(
            models.AcceptedJudgeJudgeConflict.first_judge_id,
            models.AcceptedJudgeJudgeConflict.second_judge_id,
            models.AcceptedJudgeJudgeConflict.kind_id,
            models.AcceptedJudgeJudgeConflict.level,
        )
        .join(
            models.Debate,
            models.Debate.id == models.AcceptedJudgeJudgeConflict.debate_id,
        )
        .where(models.Debate.round_id == round_id),
    )
    for first_judge_id, second_judge_id, kind_id, level in judge_judge:
        judge_ids = frozenset({JudgeId(first_judge_id), JudgeId(second_judge_id)})
        accepted[judge_ids, JudgeJudgeConflict(kind_id=kind_id)] = level

    shared_institution = await session.execute(
        select(
            models.AcceptedSharedInstitution.first_judge_id,
            models.AcceptedSharedInstitution.second_judge_id,
            models.AcceptedSharedInstitution.institution_id,
            models.AcceptedSharedInstitution.level,
        )
        .join(
            models.Debate,
            models.Debate.id == models.AcceptedSharedInstitution.debate_id,
        )
        .where(models.Debate.round_id == round_id),
    )
    for first_judge_id, second_judge_id, institution_id, level in shared_institution:
        judge_ids = frozenset({JudgeId(first_judge_id), JudgeId(second_judge_id)})
        accepted[judge_ids, SharedInstitution(institution_id=institution_id)] = level

    return accepted


async def _change_roles(
    session: AsyncSession,
    round_id: int,
    roles: Mapping[JudgeId, JudgeRole],
) -> None:
    """Give judges new roles in the debates that they are on.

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
    for conflict in conflicts:
        match conflict:
            case ConflictWithSpeaker():
                accepted = _accepted_with_speaker(tournament_id, debate_id, conflict)
            case ConflictWithJudge():
                accepted = _accepted_with_judge(tournament_id, debate_id, conflict)
            case _:  # pragma: no cover
                assert_never(conflict)
        await session.merge(accepted)
    await session.flush()


def _accepted_with_judge(
    tournament_id: int,
    debate_id: DebateId,
    conflict: ConflictWithJudge,
) -> models.Base:
    first_judge_id = min(conflict.judge_id, conflict.other_judge_id)
    second_judge_id = max(conflict.judge_id, conflict.other_judge_id)
    match conflict.reason:
        case SharedInstitution(institution_id=institution_id):
            return models.AcceptedSharedInstitution(
                debate_id=debate_id,
                first_judge_id=first_judge_id,
                second_judge_id=second_judge_id,
                tournament_id=tournament_id,
                institution_id=institution_id,
                level=conflict.level,
            )
        case JudgeJudgeConflict(kind_id=kind_id):
            return models.AcceptedJudgeJudgeConflict(
                debate_id=debate_id,
                first_judge_id=first_judge_id,
                second_judge_id=second_judge_id,
                kind_id=kind_id,
                level=conflict.level,
            )
        case _:  # pragma: no cover
            assert_never(conflict.reason)


def _accepted_with_speaker(
    tournament_id: int,
    debate_id: DebateId,
    conflict: ConflictWithSpeaker,
) -> models.Base:
    match conflict.reason:
        case SameInstitution(institution_id=institution_id):
            return models.AcceptedSameInstitution(
                debate_id=debate_id,
                judge_id=conflict.judge_id,
                speaker_id=conflict.speaker.id,
                team_id=conflict.speaker.team_id,
                tournament_id=tournament_id,
                institution_id=institution_id,
                level=conflict.level,
            )
        case JudgeInstitutionConflict(institution_id=institution_id, kind_id=kind_id):
            return models.AcceptedJudgeInstitutionConflict(
                debate_id=debate_id,
                judge_id=conflict.judge_id,
                speaker_id=conflict.speaker.id,
                team_id=conflict.speaker.team_id,
                institution_id=institution_id,
                kind_id=kind_id,
                level=conflict.level,
            )
        case JudgeSpeakerConflict(kind_id=kind_id):
            return models.AcceptedJudgeSpeakerConflict(
                debate_id=debate_id,
                judge_id=conflict.judge_id,
                speaker_id=conflict.speaker.id,
                team_id=conflict.speaker.team_id,
                kind_id=kind_id,
                level=conflict.level,
            )
        case SpeakerInstitutionConflict(institution_id=institution_id, kind_id=kind_id):
            return models.AcceptedSpeakerInstitutionConflict(
                debate_id=debate_id,
                judge_id=conflict.judge_id,
                speaker_id=conflict.speaker.id,
                team_id=conflict.speaker.team_id,
                institution_id=institution_id,
                kind_id=kind_id,
                level=conflict.level,
            )
        case _:  # pragma: no cover
            assert_never(conflict.reason)
