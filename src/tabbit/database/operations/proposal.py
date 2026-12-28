import asyncio
from collections.abc import Mapping
from typing import assert_never
from typing import final

from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.judge_availability import list_judge_availability
from tabbit.database.operations.panel import load_panels
from tabbit.database.operations.panel import move_judges
from tabbit.database.operations.standings import list_team_standings
from tabbit.debating.judges import JudgeId
from tabbit.debating.panels import Move
from tabbit.debating.proposals import JudgeAllocation
from tabbit.debating.proposals import JudgeRecord
from tabbit.debating.proposals import Proposal
from tabbit.debating.proposals import debates_by_importance
from tabbit.debating.rounds import DebateId
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError


@final
class TabbitProposalOutOfDateError(TabbitError):
    def __init__(self, proposal: Proposal) -> None:
        super().__init__("These are not the moves that are proposed now.")
        self.proposal = proposal


async def get_proposal(session: AsyncSession, round_id: int) -> Proposal:
    """Propose a debate and a role for each of a round's free judges."""
    round_model = await session.get_one(models.Round, round_id)
    panels = await load_panels(session, round_model)
    judges = await list_judge_availability(session, round_id)
    times_judged = await _count_judged_teams(session, round_model.tournament_id)
    by_importance = await _list_debates_by_importance(session, round_model)
    allocation = JudgeAllocation(
        panels=panels,
        records={
            JudgeId(entry.judge.id): JudgeRecord(
                score=entry.score_in_round,
                highest_role=entry.judge.highest_role,
                times_judged=times_judged.get(entry.judge.id, {}),
            )
            for entry in judges
        },
        debates_by_importance=by_importance,
        panel_sizes=round_model.format.rules.panel_sizes,
        smallest_panel=round_model.smallest_panel,
    )
    return await asyncio.to_thread(allocation.propose)


async def make_proposed_moves(
    session: AsyncSession,
    round_id: int,
    moves: Mapping[JudgeId, Move],
) -> None:
    """Put a round's free judges on the debates that are proposed for them.

    Raises:
        TabbitProposalOutOfDateError: If `moves` are not what is proposed now.
    """
    proposal = await get_proposal(session, round_id)
    current = proposal.moves()
    if moves != current:
        raise TabbitProposalOutOfDateError(proposal)

    await move_judges(session, round_id, current)


async def _count_judged_teams(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, dict[int, int]]:
    """Count how often each judge in a tournament has judged each team, if ever.

    It includes the debates that they are to judge.
    """
    rows = await session.execute(
        select(models.DebateJudge.judge_id, models.DebateTeam.team_id, func.count())
        .join(
            models.DebateTeam,
            models.DebateTeam.debate_id == models.DebateJudge.debate_id,
        )
        .join(models.Debate, models.Debate.id == models.DebateJudge.debate_id)
        .join(models.Round, models.Round.id == models.DebateJudge.round_id)
        .where(
            models.Round.tournament_id == tournament_id,
            models.is_judge_taking_part(models.DebateJudge),
        )
        .group_by(models.DebateJudge.judge_id, models.DebateTeam.team_id),
    )
    times_judged: dict[int, dict[int, int]] = {}
    for judge_id, team_id, times in rows:
        times_judged.setdefault(judge_id, {})[team_id] = times
    return times_judged


async def _list_debates_by_importance(
    session: AsyncSession,
    round_model: models.Round,
) -> list[list[DebateId]]:
    rows = await session.execute(
        select(models.Debate.id, models.DebateTeam.team_id)
        .join(models.Debate.teams)
        .join(models.Debate.debate_room)
        .join(models.DebateRoom.room)
        .where(models.Debate.round_id == round_model.id)
        .order_by(models.Room.sequence),
    )
    team_ids: dict[DebateId, list[int]] = {}
    for debate_id, team_id in rows:
        team_ids.setdefault(DebateId(debate_id), []).append(team_id)
    match round_model.kind:
        case RoundKind.PRELIMINARY:
            standings = await list_team_standings(session, round_model.tournament_id)
            return debates_by_importance(
                team_ids,
                {entry.team.id: entry.standing.record.bracket for entry in standings},
            )
        case RoundKind.ELIMINATION:
            return [list(team_ids)]
        case _:  # pragma: no cover
            assert_never(round_model.kind)
