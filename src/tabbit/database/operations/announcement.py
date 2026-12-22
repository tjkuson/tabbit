from typing import assert_never
from typing import final

from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.panel import list_seats
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import Unannounced
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Seat
from tabbit.exceptions import TabbitError


@final
class TabbitDrawChangedError(TabbitError):
    def __init__(self, changes: Changes) -> None:
        super().__init__("People have to be told how the draw differs from this one.")
        self.changes = changes


@final
class TabbitDrawUnannouncedError(TabbitError):
    pass


@final
class TabbitChangesOutOfDateError(TabbitError):
    def __init__(self, changes: Changes) -> None:
        super().__init__("These are not the changes since the draw was announced.")
        self.changes = changes


async def announce_draw(
    session: AsyncSession,
    round_id: int,
    shown: Announcement,
) -> None:
    """Record that people have been told about a round's draw, as it is now.

    This replaces what they were told before.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.
        shown: The draw as people were shown it.

    Raises:
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
        TabbitOtherDrawError: If people were not shown the draw's debates.
        TabbitDrawChangedError: If the draw differs from what people were shown in
            a way that they have to be told. The error has what they have to be
            told.
    """
    round_model = await session.get_one(models.Round, round_id)
    found_ids = await session.scalars(
        select(models.Judge.id).where(
            models.Judge.id.in_(shown.seats),
            models.Judge.tournament_id == round_model.tournament_id,
        ),
    )
    missing_ids = shown.seats.keys() - {JudgeId(found) for found in found_ids}
    if len(missing_ids) > 0:
        raise TabbitJudgesNotFoundError(missing_ids)

    now = await _describe_draw(session, round_id)
    held = await _list_held_debates(session, round_id)
    changes = shown.changes_to(now, held)
    if len(changes.moved_debates) > 0 or len(changes.moved_judges) > 0:
        raise TabbitDrawChangedError(changes)

    await _replace_announcement(session, round_model, now)


async def announce_changes(
    session: AsyncSession,
    round_id: int,
    changes: Changes,
) -> None:
    """Record that people have been told what has changed since the announcement.

    They then know the round's draw as it is now, which replaces what they were
    told before.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.
        changes: The changes that people have been told.

    Raises:
        TabbitDrawUnannouncedError: If people have not been told about the draw.
        TabbitChangesOutOfDateError: If those are not the changes there are now.
            The error has the ones there are.
    """
    announcement = await get_announcement(session, round_id)
    match announcement:
        case Unannounced():
            raise TabbitDrawUnannouncedError
        case Announcement():
            current = await list_changes_since(session, round_id, announcement)
        case _:  # pragma: no cover
            assert_never(announcement)
    if changes != current:
        raise TabbitChangesOutOfDateError(current)

    round_model = await session.get_one(models.Round, round_id)
    now = await _describe_draw(session, round_id)
    await _replace_announcement(session, round_model, now)


async def get_announcement(
    session: AsyncSession,
    round_id: int,
) -> Announcement | Unannounced:
    """Give what people were last told about a round's draw."""
    room_rows = await session.execute(
        select(
            models.AnnouncedDebate.debate_id,
            models.AnnouncedDebate.room_name,
        ).where(models.AnnouncedDebate.round_id == round_id),
    )
    room_names = {DebateId(debate_id): room_name for debate_id, room_name in room_rows}
    if len(room_names) == 0:
        return Unannounced()

    seat_rows = await session.execute(
        select(
            models.AnnouncedJudge.judge_id,
            models.AnnouncedJudge.debate_id,
            models.AnnouncedJudge.role,
        ).where(models.AnnouncedJudge.round_id == round_id),
    )
    seats = {
        JudgeId(judge_id): Seat(debate_id=DebateId(debate_id), role=role)
        for judge_id, debate_id, role in seat_rows
    }
    return Announcement(room_names=room_names, seats=seats)


async def list_changes_since(
    session: AsyncSession,
    round_id: int,
    announcement: Announcement,
) -> Changes:
    """List what has changed in a round's draw since people were told about it."""
    now = await _describe_draw(session, round_id)
    held = await _list_held_debates(session, round_id)
    return announcement.changes_to(now, held)


async def _describe_draw(session: AsyncSession, round_id: int) -> Announcement:
    """Give what an announcement of a round's draw would tell people now."""
    room_rows = await session.execute(
        select(models.DebateRoom.debate_id, models.Room.name)
        .join(models.DebateRoom.room)
        .where(models.DebateRoom.round_id == round_id),
    )
    room_names = {DebateId(debate_id): room_name for debate_id, room_name in room_rows}
    seats = await list_seats(session, round_id)
    return Announcement(room_names=room_names, seats=seats)


async def _replace_announcement(
    session: AsyncSession,
    round_model: models.Round,
    announcement: Announcement,
) -> None:
    """Record what people have been told about a round's draw, in place of the last."""
    await session.execute(
        delete(models.AnnouncedDebate).where(
            models.AnnouncedDebate.round_id == round_model.id,
        ),
    )
    session.add_all(
        models.AnnouncedDebate(
            debate_id=debate_id,
            round_id=round_model.id,
            room_name=room_name,
        )
        for debate_id, room_name in announcement.room_names.items()
    )
    await session.flush()
    session.add_all(
        models.AnnouncedJudge(
            debate_id=seat.debate_id,
            judge_id=judge_id,
            round_id=round_model.id,
            tournament_id=round_model.tournament_id,
            role=seat.role,
        )
        for judge_id, seat in announcement.seats.items()
    )
    await session.flush()


async def _list_held_debates(session: AsyncSession, round_id: int) -> set[DebateId]:
    """List a round's debates that have a ballot."""
    held_ids = await session.scalars(
        select(models.Debate.id).where(
            models.Debate.round_id == round_id,
            models.Debate.ballot_revision > 0,
        ),
    )
    return {DebateId(debate_id) for debate_id in held_ids}
