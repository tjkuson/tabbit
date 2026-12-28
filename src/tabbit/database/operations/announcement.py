import collections
from collections.abc import Mapping
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.debate import list_debates_in_rounds
from tabbit.database.operations.judge import check_judges
from tabbit.database.operations.team import check_teams
from tabbit.debating.announcements import AnnouncedDebate
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import DeletedTeam
from tabbit.debating.announcements import Draw
from tabbit.debating.announcements import DrawnDebate
from tabbit.debating.announcements import Unannounced
from tabbit.debating.debates import DebateId
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.positions import TabbitPositionsNotInFormatError
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError


@final
class TabbitDrawChangedError(TabbitError):
    def __init__(self, changes: Changes) -> None:
        super().__init__("People have to be told how the draw differs from this one.")
        self.changes = changes


async def announce_draw(
    session: AsyncSession,
    round_id: int,
    shown: Mapping[DebateId, DrawnDebate],
) -> Announcement:
    """Record that people have been told about a round's draw, as they were shown it.

    It has to be the draw as it is now, except for debates that have been held.

    Raises:
        TabbitPositionsNotInFormatError: If people were shown positions that no debate
            in the round could have.
        TabbitTeamsNotFoundError: If a team is not in the tournament.
        TabbitJudgesNotFoundError: If a judge is not in the tournament.
        TabbitOtherDrawError: If people were shown a debate that is not in the draw.
        TabbitDrawChangedError: If the draw differs from what people were shown in
            a way that they have to be told.
    """
    round_model = await session.get_one(models.Round, round_id)
    rules = round_model.format.rules
    possible = {rules.positions, rules.positions_drawn(round_model.kind)}
    if not possible.issuperset(debate.positions.kind for debate in shown.values()):
        raise TabbitPositionsNotInFormatError

    team_ids = {
        team_id
        for debate in shown.values()
        for team_id in debate.positions.team_ids.values()
    }
    await check_teams(session, round_model.tournament_id, team_ids)
    judge_ids = {
        judge_id for debate in shown.values() for judge_id in debate.judge_roles
    }
    await check_judges(session, round_model.tournament_id, judge_ids)
    now = await get_draw(session, round_id)
    announcement = Announcement.of(shown)
    changes = announcement.changes_to(now)
    if changes != Changes():
        raise TabbitDrawChangedError(changes)

    await _replace_announcement(session, round_model, shown)
    return announcement


async def is_any_preliminary_draw_announced(
    session: AsyncSession,
    tournament_id: int,
) -> bool:
    is_announced = await session.scalars(
        select(
            exists().where(
                models.AnnouncedDraw.round_id == models.Round.id,
                models.Round.tournament_id == tournament_id,
                models.Round.kind == RoundKind.PRELIMINARY,
            ),
        ),
    )
    return is_announced.one()


async def get_announcement(
    session: AsyncSession,
    round_id: int,
) -> Announcement | Unannounced:
    if await session.get(models.AnnouncedDraw, round_id) is None:
        return Unannounced()

    round_model = await session.get_one(models.Round, round_id)
    positions = round_model.format.rules.positions_announced(round_model.kind)
    debates = await session.scalars(
        select(models.AnnouncedDebate).where(
            models.AnnouncedDebate.round_id == round_id,
        ),
    )
    teams = await session.scalars(
        select(models.AnnouncedTeam).where(models.AnnouncedTeam.round_id == round_id),
    )
    team_ids = collections.defaultdict[int, dict[str, int | DeletedTeam]](dict)
    for team in teams:
        team_ids[team.debate_id][team.position_name] = (
            DeletedTeam if team.team_id is None else team.team_id
        )
    judges = await session.scalars(
        select(models.AnnouncedJudge).where(models.AnnouncedJudge.round_id == round_id),
    )
    judge_roles = collections.defaultdict[int, dict[JudgeId, JudgeRole]](dict)
    for judge in judges:
        judge_roles[judge.debate_id][JudgeId(judge.judge_id)] = judge.role
    return Announcement(
        {
            DebateId(debate.debate_id): AnnouncedDebate(
                room_name=debate.room_name,
                team_ids={
                    position: team_ids[debate.debate_id][position.name]
                    for position in positions
                    if position.name in team_ids[debate.debate_id]
                },
                judge_roles=judge_roles[debate.debate_id],
            )
            for debate in debates
        },
    )


async def list_changes_since(
    session: AsyncSession,
    round_id: int,
    announcement: Announcement,
) -> Changes:
    now = await get_draw(session, round_id)
    return announcement.changes_to(now)


async def get_draw(session: AsyncSession, round_id: int) -> Draw:
    debates = await list_debates_in_rounds(session, [round_id])
    by_status: dict[DebateStatus, dict[DebateId, DrawnDebate]] = {
        status: {} for status in DebateStatus
    }
    for debate in debates:
        by_status[debate.status][DebateId(debate.id)] = DrawnDebate(
            room_name=debate.room.name,
            positions=debate.debate.positions,
            judge_roles=debate.judge_roles,
        )
    return Draw(
        to_be_held=by_status[DebateStatus.TO_BE_HELD],
        held=by_status[DebateStatus.HELD],
        forfeited=by_status[DebateStatus.FORFEITED],
    )


async def _replace_announcement(
    session: AsyncSession,
    round_model: models.Round,
    shown: Mapping[DebateId, DrawnDebate],
) -> None:
    await session.execute(
        delete(models.AnnouncedDraw).where(
            models.AnnouncedDraw.round_id == round_model.id,
        ),
    )
    session.add(models.AnnouncedDraw(round_id=round_model.id))
    await session.flush()
    session.add_all(
        models.AnnouncedDebate(
            debate_id=debate_id,
            round_id=round_model.id,
            room_name=debate.room_name,
        )
        for debate_id, debate in shown.items()
    )
    await session.flush()
    session.add_all(
        models.AnnouncedTeam(
            debate_id=debate_id,
            position_name=position.name,
            team_id=team_id,
            round_id=round_model.id,
            tournament_id=round_model.tournament_id,
            round_kind=round_model.kind,
            format=round_model.format,
        )
        for debate_id, debate in shown.items()
        for position, team_id in debate.positions.team_ids.items()
    )
    session.add_all(
        models.AnnouncedJudge(
            debate_id=debate_id,
            judge_id=judge_id,
            round_id=round_model.id,
            tournament_id=round_model.tournament_id,
            role=role,
        )
        for debate_id, debate in shown.items()
        for judge_id, role in debate.judge_roles.items()
    )
    await session.flush()
