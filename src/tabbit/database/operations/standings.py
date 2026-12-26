from collections.abc import Collection
from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.schemas.standings import DebateInRound
from tabbit.database.schemas.standings import RankedSpeaker
from tabbit.database.schemas.standings import RankedTeam
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import UndecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import rank_speakers
from tabbit.debating.british_parliamentary import rank_teams
from tabbit.debating.rounds import RoundKind


async def list_team_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[RankedTeam]:
    """Rank a tournament's teams on its preliminary rounds, from the best."""
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    decided = await _list_decided_debates(session, tournament_id)
    return [
        RankedTeam(team=teams[standing.team_id], standing=standing)
        for standing in rank_teams(teams, decided.values())
    ]


async def list_speaker_standings(
    session: AsyncSession,
    tournament_id: int,
    tag_ids: Collection[int],
) -> list[RankedSpeaker]:
    """Rank a tournament's speakers on its preliminary rounds, from the best.

    Given any tags, only the speakers who have one of them are ranked.
    """
    query = (
        select(models.Speaker)
        .where(models.Speaker.tournament_id == tournament_id)
        .options(joinedload(models.Speaker.team))
    )
    if len(tag_ids) > 0:
        tagged = select(models.SpeakerTag.speaker_id).where(
            models.SpeakerTag.tag_id.in_(tag_ids),
        )
        query = query.where(models.Speaker.id.in_(tagged))
    result = await session.scalars(query)
    speaker_models = {speaker_model.id: speaker_model for speaker_model in result}
    decided = await _list_decided_debates(session, tournament_id)
    ranked = []
    for standing in rank_speakers(speaker_models, decided):
        speaker_model = speaker_models[standing.speaker_id]
        ranked.append(
            RankedSpeaker(
                speaker=speaker_model.to_schema(),
                team=speaker_model.team.to_schema(),
                standing=standing,
            ),
        )
    return ranked


async def _list_decided_debates(
    session: AsyncSession,
    tournament_id: int,
) -> dict[DebateInRound, DecidedPreliminaryDebate]:
    """Give a tournament's preliminary debates that have a ballot, in round order."""
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Round)
        .where(
            models.Round.tournament_id == tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .order_by(models.Round.sequence, models.Debate.id)
        .options(
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ),
    )
    decided = {}
    for debate_model in debate_models:
        debate = debate_model.to_preliminary()
        match debate:
            case DecidedPreliminaryDebate():
                in_round = DebateInRound(
                    round_id=debate_model.round_id,
                    debate_id=debate_model.id,
                )
                decided[in_round] = debate
            case UndecidedPreliminaryDebate():
                pass
            case _:  # pragma: no cover
                assert_never(debate)
    return decided
