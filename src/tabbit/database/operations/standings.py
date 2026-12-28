from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations import wsdc
from tabbit.database.operations.formats import operations_of
from tabbit.database.schemas.standings import RankedSpeaker
from tabbit.database.schemas.standings import RankedTeam
from tabbit.database.schemas.standings import SpeakerStanding
from tabbit.debating.formats import Format
from tabbit.debating.formats import TabbitNoRepliesError
from tabbit.debating.teams import TeamKind


async def list_team_standings(
    session: AsyncSession,
    tournament_id: int,
) -> list[RankedTeam]:
    """Rank a tournament's teams on its preliminary rounds, from the best."""
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    operations = operations_of(tournament_model.format)
    standings = await operations.rank_teams(session, tournament_id, teams)
    return [
        RankedTeam(team=teams[standing.team_id], standing=standing)
        for standing in standings
    ]


async def list_speaker_standings(
    session: AsyncSession,
    tournament_id: int,
    tag_ids: Collection[int],
) -> list[RankedSpeaker]:
    """Rank a tournament's speakers on its preliminary rounds, from the best.

    Given any tags, only the speakers who have one of them are ranked. Nobody on a
    swing team is.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    speaker_models = await _list_speakers_to_rank(session, tournament_id, tag_ids)
    operations = operations_of(tournament_model.format)
    standings = await operations.rank_speakers(session, tournament_id, speaker_models)
    return _with_speakers(speaker_models, standings)


async def list_reply_standings(
    session: AsyncSession,
    tournament_id: int,
    tag_ids: Collection[int],
) -> list[RankedSpeaker]:
    """Rank speakers as `list_speaker_standings` does, but on their reply speeches.

    Raises:
        TabbitNoRepliesError: If the tournament's format does not have them.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    speaker_models = await _list_speakers_to_rank(session, tournament_id, tag_ids)
    match tournament_model.format:
        case Format.WSDC:
            standings = await wsdc.rank_replies(session, tournament_id, speaker_models)
        case Format.BRITISH_PARLIAMENTARY:
            raise TabbitNoRepliesError
        case _:  # pragma: no cover
            assert_never(tournament_model.format)
    return _with_speakers(speaker_models, standings)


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


def _with_speakers(
    speaker_models: Mapping[int, models.Speaker],
    standings: Iterable[SpeakerStanding],
) -> list[RankedSpeaker]:
    ranked = []
    for standing in standings:
        speaker_model = speaker_models[standing.speaker_id]
        ranked.append(
            RankedSpeaker(
                speaker=speaker_model.to_schema(),
                team=speaker_model.team.to_schema(),
                standing=standing,
            ),
        )
    return ranked
