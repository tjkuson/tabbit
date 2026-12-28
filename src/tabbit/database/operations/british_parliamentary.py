"""Loading, drawing, and deciding the debates of British Parliamentary tournaments."""

import asyncio
import secrets
from collections.abc import Collection
from collections.abc import Sequence
from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import with_polymorphic
from sqlalchemy.sql.base import ExecutableOption

from tabbit.database import models
from tabbit.database.operations.preliminary_debates import list_earlier_rounds
from tabbit.database.operations.preliminary_debates import list_preliminary_debates
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.standings import DebateInRound
from tabbit.database.schemas.team import Team
from tabbit.debating import british_parliamentary
from tabbit.debating.formats import Format
from tabbit.debating.positions import TeamPositions
from tabbit.debating.results import check_speakers
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule


def loading_results() -> list[ExecutableOption]:
    results = with_polymorphic(
        models.DebateResult,
        [
            models.BritishParliamentaryPreliminaryResult,
            models.BritishParliamentaryEliminationResult,
        ],
        flat=True,
    )
    preliminary = results.BritishParliamentaryPreliminaryResult
    elimination = results.BritishParliamentaryEliminationResult
    return [
        joinedload(models.Debate.result.of_type(results)).options(
            selectinload(preliminary.speeches),
            selectinload(elimination.advancing_teams),
        ),
    ]


def to_preliminary(
    debate_model: models.Debate,
    schedule: DrawSchedule,
) -> british_parliamentary.PreliminaryDebate:
    positions = debate_model.positions_drawn(british_parliamentary.Position)
    result_model = debate_model.result
    if not isinstance(result_model, models.BritishParliamentaryPreliminaryResult):
        return british_parliamentary.PreliminaryDebate(positions=positions)

    speeches = {}
    for position, team_id in positions.team_ids.items():
        first, second = (
            speech.to_domain()
            for speech in result_model.speeches
            if speech.team_id == team_id
        )
        speeches[position] = (first, second)
    return british_parliamentary.PreliminaryDebate(
        positions=positions,
        outcome=british_parliamentary.PreliminaryResult(speeches=frozendict(speeches)),
    )


def to_elimination(
    debate_model: models.Debate,
    break_debate: models.BreakDebate,
) -> british_parliamentary.EliminationDebate:
    positions = debate_model.positions_drawn(british_parliamentary.Position)
    result_model = debate_model.result
    if not isinstance(result_model, models.BritishParliamentaryEliminationResult):
        return british_parliamentary.EliminationDebate(
            positions=positions,
            advancing_count=break_debate.advancing_count,
        )

    advancing_ids = {
        advancing_team.team_id for advancing_team in result_model.advancing_teams
    }
    advancing = frozenset(
        position
        for position, team_id in positions.team_ids.items()
        if team_id in advancing_ids
    )
    return british_parliamentary.EliminationDebate(
        positions=positions,
        advancing_count=break_debate.advancing_count,
        outcome=british_parliamentary.EliminationResult(advancing),
    )


async def list_debates_by_round(
    session: AsyncSession,
    tournament_id: int,
) -> dict[DebateInRound, british_parliamentary.PreliminaryDebate]:
    """List a tournament's preliminary debates, in order of round."""
    schedule = await get_draw_schedule(session, tournament_id)
    debate_models = await list_preliminary_debates(
        session,
        tournament_id,
        loading_results(),
    )
    return {
        DebateInRound(
            round_id=debate_model.round_id,
            debate_id=debate_model.id,
        ): to_preliminary(debate_model, schedule)
        for debate_model in debate_models
    }


async def get_draw_schedule(
    session: AsyncSession,
    tournament_id: int,
) -> DrawSchedule:
    return DrawnRoundByRound(seeded_rounds=0)


async def draw_preliminary_round(
    session: AsyncSession,
    round_model: models.Round,
    teams: Collection[Team],
    available_ids: Collection[int],
) -> list[british_parliamentary.PreliminaryDebate]:
    schedule = await get_draw_schedule(session, round_model.tournament_id)
    earlier_rounds = await list_earlier_rounds(
        session,
        round_model,
        loading_results(),
    )
    every_history = british_parliamentary.team_histories(
        [team.id for team in teams],
        [
            [to_preliminary(debate_model, schedule) for debate_model in debate_models]
            for _, debate_models in earlier_rounds
        ],
    )
    return await asyncio.to_thread(
        british_parliamentary.draw,
        {team_id: every_history[team_id] for team_id in available_ids},
        secrets.randbelow,
    )


def positions_for_elimination(
    team_ids: Sequence[int],
) -> TeamPositions[british_parliamentary.Position]:
    return TeamPositions.by_lot(
        british_parliamentary.Position,
        team_ids,
        secrets.SystemRandom(),
    )


async def rank_teams(
    session: AsyncSession,
    tournament_id: int,
    team_ids: Collection[int],
) -> list[british_parliamentary.TeamStanding]:
    debates = await list_debates_by_round(session, tournament_id)
    return british_parliamentary.rank_teams(team_ids, debates.values())


async def rank_speakers(
    session: AsyncSession,
    tournament_id: int,
    speaker_ids: Collection[int],
) -> list[british_parliamentary.SpeakerStanding[DebateInRound]]:
    debates = await list_debates_by_round(session, tournament_id)
    return british_parliamentary.rank_speakers(speaker_ids, debates)


def check_preliminary_result(
    details: DebateDetails,
    result: british_parliamentary.PreliminaryResult,
) -> None:
    """Check that the speakers spoke for their own teams.

    Raises:
        TabbitSpeakerNotOnTeamError: If one of them did not.
    """
    for position, pair in result.speeches.items():
        check_speakers(
            [speech.speaker_id for speech in pair],
            on_team=details.teams[position].speaker_ids,
        )


def new_result(
    details: DebateDetails,
    result: british_parliamentary.Result,
) -> models.DebateResult:
    match result:
        case british_parliamentary.PreliminaryResult():
            return models.BritishParliamentaryPreliminaryResult(
                debate_id=details.id,
                round_kind=details.round.kind,
                format=Format.BRITISH_PARLIAMENTARY,
                speeches=[
                    models.BritishParliamentarySpeech(
                        team_id=details.teams[position].id,
                        sequence=sequence,
                        speaker_id=speech.speaker_id,
                        points=speech.points,
                    )
                    for position, pair in result.speeches.items()
                    for sequence, speech in enumerate(pair, start=1)
                ],
            )
        case british_parliamentary.EliminationResult():
            return models.BritishParliamentaryEliminationResult(
                debate_id=details.id,
                round_kind=details.round.kind,
                format=Format.BRITISH_PARLIAMENTARY,
                advancing_teams=[
                    models.BritishParliamentaryAdvancingTeam(
                        team_id=details.teams[position].id,
                    )
                    for position in result.advancing
                ],
            )
        case _:  # pragma: no cover
            assert_never(result)


async def list_speakers_in_results(session: AsyncSession, team_id: int) -> set[int]:
    speaker_ids = await session.scalars(
        select(models.BritishParliamentarySpeech.speaker_id).where(
            models.BritishParliamentarySpeech.team_id == team_id,
        ),
    )
    return set(speaker_ids)
