from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.tab import load_tab
from tabbit.database.schemas.standings import RankedSpeaker
from tabbit.database.schemas.standings import RankedTeam
from tabbit.debating.format_rules import TabbitNoRepliesError
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.teams import TeamKind


async def list_team_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[RankedTeam]:
    """Rank a tournament's teams on its preliminary rounds, from the best."""
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    competing = {
        team_id for team_id, team in teams.items() if team.kind == TeamKind.COMPETING
    }
    tab = await load_tab(session, tournament_id)
    return [
        RankedTeam(team=teams[standing.team_id], standing=standing)
        for standing in tab.rank_teams(competing)
    ]


async def list_speaker_standings(
    session: AsyncSession,
    tournament_id: int,
    kind: SpeechKind,
    tag_ids: Collection[int],
) -> list[RankedSpeaker]:
    """Rank a tournament's speakers on its preliminary rounds, from the best.

    Given any tags, only the speakers who have one of them are ranked. Nobody on a
    swing team is.

    Raises:
        TabbitNoRepliesError: If it would rank replies, and the format has none.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    if kind is SpeechKind.REPLY and not tournament_model.format.rules.has_replies:
        raise TabbitNoRepliesError
    speaker_models = await _list_speakers_to_rank(session, tournament_id, tag_ids)
    tab = await load_tab(session, tournament_id)
    ranked = []
    for standing in tab.rank_speakers(speaker_models.keys(), kind):
        speaker_model = speaker_models[standing.speaker_id]
        ranked.append(
            RankedSpeaker(
                speaker=speaker_model.to_schema(),
                team=speaker_model.team.to_schema(),
                standing=standing,
            ),
        )
    return ranked


async def _list_speakers_to_rank(
    session: AsyncSession,
    tournament_id: int,
    tag_ids: Collection[int],
) -> dict[int, models.Speaker]:
    query = (
        select(models.Speaker)
        .join(models.Speaker.team)
        .where(
            models.Speaker.tournament_id == tournament_id,
            models.Team.kind == TeamKind.COMPETING,
        )
        .options(
            contains_eager(models.Speaker.team),
            selectinload(models.Speaker.tags),
        )
    )
    if len(tag_ids) > 0:
        tagged = select(models.SpeakerTag.speaker_id).where(
            models.SpeakerTag.tag_id.in_(tag_ids),
        )
        query = query.where(models.Speaker.id.in_(tagged))
    speaker_models = await session.scalars(query)
    return {speaker_model.id: speaker_model for speaker_model in speaker_models}
