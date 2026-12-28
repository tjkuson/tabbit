"""Which model has the tournaments, results, and speeches of each format."""

from collections.abc import Collection
from collections.abc import Mapping
from fractions import Fraction
from typing import assert_never

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import with_polymorphic
from sqlalchemy.sql.base import ExecutableOption

from tabbit.database import models
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.formats import Debate
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.formats import TabbitResultKindError
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.results import Undecided
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import Speech
from tabbit.debating.speeches import SpeechKind


def new_tournament(regulations: Regulations) -> models.Tournament:
    match regulations:
        case british_parliamentary.Regulations():
            return models.BritishParliamentaryTournament()
        case wsdc.Regulations():
            return models.WsdcTournament.from_regulations(regulations)
        case australs.Regulations():
            return models.AustralsTournament.from_regulations(regulations)
        case _:  # pragma: no cover
            assert_never(regulations)


def new_result(details: DebateDetails, decided: Debate) -> models.DebateResult:
    """Give the model for how somebody's result has decided a debate."""
    outcome = decided.outcome
    if outcome is Undecided:  # pragma: no cover
        raise TabbitResultKindError
    match outcome:
        case british_parliamentary.PreliminaryResult():
            return models.BritishParliamentaryPreliminaryResult.from_domain(
                details, outcome
            )
        case british_parliamentary.EliminationResult():
            return models.BritishParliamentaryEliminationResult.from_domain(
                details, outcome
            )
        case wsdc.PanelDecision():
            return models.WsdcPanelDecision.from_domain(details, outcome)
        case wsdc.Walkover():
            return models.WsdcWalkover.from_domain(details, outcome)
        case australs.PanelDecision():
            return models.AustralsPanelDecision.from_domain(details, outcome)
        case Ruling():
            return models.Ruling.from_domain(details, outcome)
        case wsdc.Forfeit():  # pragma: no cover
            raise TabbitResultKindError
        case _:  # pragma: no cover
            assert_never(outcome)


def loading_results() -> ExecutableOption:
    """Load whatever the result of a debate is made of along with the debate."""
    results = with_polymorphic(models.DebateResult, "*", flat=True)
    of_wsdc = results.WsdcPanelDecision
    of_australs = results.AustralsPanelDecision
    return joinedload(models.Debate.result.of_type(results)).options(
        selectinload(results.Ruling.winners),
        selectinload(results.PanelDecision.panel),
        selectinload(results.BritishParliamentaryPreliminaryResult.speeches),
        selectinload(results.BritishParliamentaryEliminationResult.advancing_teams),
        selectinload(of_wsdc.announced_speakers),
        selectinload(of_wsdc.speeches).selectinload(models.WsdcSpeech.marks),
        selectinload(results.WsdcWalkover.absent_teams),
        selectinload(of_australs.speeches).selectinload(models.AustralsSpeech.marks),
        selectinload(of_australs.iron_person_teams),
    )


async def list_speakers_in_results(session: AsyncSession, team_id: int) -> set[int]:
    """List a team's speakers whom a result names."""
    formats = await session.scalars(
        select(models.Tournament.format)
        .join(models.Team, models.Team.tournament_id == models.Tournament.id)
        .where(models.Team.id == team_id),
    )
    speaker = _speaker_model(formats.one())
    speaker_ids = await session.scalars(
        select(speaker.speaker_id).where(speaker.team_id == team_id),
    )
    return {*speaker_ids}


def _speaker_model(
    format_: Format,
) -> type[
    models.BritishParliamentarySpeech
    | models.WsdcAnnouncedSpeaker
    | models.AustralsSpeech
]:
    match format_:
        case Format.BRITISH_PARLIAMENTARY:
            return models.BritishParliamentarySpeech
        case Format.WSDC:
            return models.WsdcAnnouncedSpeaker
        case Format.AUSTRALS:
            return models.AustralsSpeech
        case _:  # pragma: no cover
            assert_never(format_)


async def list_marks_given(
    session: AsyncSession,
    format_: Format,
    tournament_id: int,
) -> Mapping[SpeechKind, Collection[Fraction]]:
    """List each mark that judges have given on a scale that the tournament chose."""
    match format_:
        case Format.BRITISH_PARLIAMENTARY | Format.WSDC:
            return {}
        case Format.AUSTRALS:
            is_reply = models.AustralsMark.sequence == len(Speech)
            rows = await session.execute(
                select(is_reply, models.AustralsMark.mark)
                .join(
                    models.Debate,
                    models.Debate.id == models.AustralsMark.debate_id,
                )
                .where(models.Debate.tournament_id == tournament_id)
                .distinct(),
            )
            marks = {kind: [] for kind in SpeechKind}
            for of_reply, mark in rows:
                kind = SpeechKind.REPLY if of_reply else SpeechKind.SUBSTANTIVE
                marks[kind].append(Fraction(mark))
            return marks
        case _:  # pragma: no cover
            assert_never(format_)
