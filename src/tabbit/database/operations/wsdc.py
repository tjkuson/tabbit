"""Loading, drawing, and deciding the debates of WSDC tournaments."""

import asyncio
import secrets
from collections.abc import Collection
from collections.abc import Sequence
from typing import assert_never
from typing import final

from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload
from sqlalchemy.orm import with_polymorphic
from sqlalchemy.sql.base import ExecutableOption

from tabbit.database import models
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.preliminary_debates import list_earlier_rounds
from tabbit.database.operations.preliminary_debates import list_preliminary_debates
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.standings import DebateInRound
from tabbit.database.schemas.team import Team
from tabbit.debating import wsdc
from tabbit.debating.formats import Format
from tabbit.debating.judges import JudgeId
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.positions import positions_after_toss
from tabbit.debating.results import TabbitJudgesWithoutBallotError
from tabbit.debating.results import TabbitJudgesWithoutVoteError
from tabbit.debating.results import TabbitResultKindError
from tabbit.debating.results import TabbitSidesNotSetError
from tabbit.debating.results import Undecided
from tabbit.debating.results import check_speakers
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.debating.teams import TeamKind
from tabbit.exceptions import TabbitError


@final
class TabbitDrawMethodInUseError(TabbitError):
    pass


@final
class TabbitBallotCountInUseError(TabbitError):
    pass


def loading_results() -> list[ExecutableOption]:
    results = with_polymorphic(
        models.DebateResult,
        [models.WsdcPanelDecision, models.WsdcWalkover],
        flat=True,
    )
    speeches = selectinload(results.WsdcPanelDecision.speeches)
    return [
        joinedload(models.Debate.result.of_type(results)).options(
            selectinload(results.WsdcPanelDecision.announced_speakers),
            speeches.selectinload(models.WsdcSpeech.marks),
            selectinload(results.WsdcPanelDecision.panel),
            selectinload(results.WsdcWalkover.absent_teams),
        ),
    ]


def to_preliminary(
    debate_model: models.Debate,
    schedule: DrawSchedule,
) -> wsdc.PreliminaryDebate:
    positions = debate_model.positions_drawn(wsdc.Side)
    withdrawn = debate_model.withdrawn()
    if len(withdrawn) > 0:
        outcome = wsdc.Forfeit(withdrawn, schedule)
    else:
        outcome = _to_outcome(positions, debate_model.result)
    return wsdc.PreliminaryDebate(positions=positions, outcome=outcome)


def to_elimination(
    debate_model: models.Debate,
    break_debate: models.BreakDebate,
) -> wsdc.EliminationDebateBeforeToss | wsdc.EliminationDebate:
    places = debate_model.positions_drawn(BracketPlace)
    if debate_model.toss is None:
        match debate_model.result:
            case None:
                return wsdc.EliminationDebateBeforeToss(positions=places)
            case models.WsdcWalkover():
                return wsdc.EliminationDebateBeforeToss(
                    positions=places,
                    outcome=debate_model.result.to_domain(),
                )
            case _:  # pragma: no cover
                raise TabbitSidesNotSetError

    positions = positions_after_toss(places, wsdc.Side, debate_model.toss.first_team_id)
    return wsdc.EliminationDebate(
        positions=positions,
        outcome=_to_outcome(positions, debate_model.result),
    )


def _to_outcome(
    positions: TeamPositions[wsdc.Side],
    result_model: models.DebateResult | None,
) -> wsdc.Result | Undecided:
    match result_model:
        case models.WsdcPanelDecision():
            return result_model.to_domain(positions.team_ids)
        case models.WsdcWalkover():
            return result_model.to_domain()
        case None:
            return Undecided
        case _:  # pragma: no cover
            raise TabbitResultKindError


async def list_debates_by_round(
    session: AsyncSession,
    tournament_id: int,
) -> dict[DebateInRound, wsdc.PreliminaryDebate]:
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
    regulations = await get_regulations(session, tournament_id)
    team_count = await count_teams_at_start(session, tournament_id)
    return regulations.draw_method.schedule(team_count)


async def draw_preliminary_round(
    session: AsyncSession,
    round_model: models.Round,
    teams: Collection[Team],
    available_ids: Collection[int],
) -> list[wsdc.PreliminaryDebate]:
    regulations = await get_regulations(session, round_model.tournament_id)
    schedule = await get_draw_schedule(session, round_model.tournament_id)
    if isinstance(schedule, DrawnInAdvance):
        raise TabbitDrawnInAdvanceError

    earlier_rounds = await list_earlier_rounds(session, round_model, loading_results())
    later_models = await session.scalars(
        select(models.Round).where(
            models.Round.tournament_id == round_model.tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
            models.Round.sequence > round_model.sequence,
        ),
    )
    await record_start(session, round_model.tournament_id)
    return await asyncio.to_thread(
        wsdc.draw,
        available_ids,
        {team.id: team.seeding_group for team in teams},
        schedule,
        round_model.preparation,
        [
            wsdc.EarlierRound(
                preparation=earlier_model.preparation,
                debates=[
                    to_preliminary(debate_model, schedule)
                    for debate_model in debate_models
                ],
            )
            for earlier_model, debate_models in earlier_rounds
        ],
        [later_model.preparation for later_model in later_models],
        regulations.ballot_count,
        secrets.SystemRandom(),
    )


def positions_for_elimination(team_ids: Sequence[int]) -> TeamPositions[BracketPlace]:
    return TeamPositions.in_order(BracketPlace, team_ids)


async def rank_teams(
    session: AsyncSession,
    tournament_id: int,
    team_ids: Collection[int],
) -> list[wsdc.TeamStanding]:
    debates = await list_debates_by_round(session, tournament_id)
    regulations = await get_regulations(session, tournament_id)
    return wsdc.rank_teams(
        team_ids,
        debates.values(),
        regulations.ballot_count,
    )


async def rank_speakers(
    session: AsyncSession,
    tournament_id: int,
    speaker_ids: Collection[int],
) -> list[wsdc.SpeakerStanding[DebateInRound]]:
    debates = await list_debates_by_round(session, tournament_id)
    return wsdc.rank_speakers(speaker_ids, debates, wsdc.SpeechKind.SUBSTANTIVE)


async def rank_replies(
    session: AsyncSession,
    tournament_id: int,
    speaker_ids: Collection[int],
) -> list[wsdc.SpeakerStanding[DebateInRound]]:
    debates = await list_debates_by_round(session, tournament_id)
    return wsdc.rank_speakers(speaker_ids, debates, wsdc.SpeechKind.REPLY)


async def get_regulations(
    session: AsyncSession, tournament_id: int
) -> wsdc.Regulations:
    tournament_model = await session.get_one(models.WsdcTournament, tournament_id)
    return tournament_model.regulations()


async def check_regulations(
    session: AsyncSession,
    tournament_id: int,
    regulations: wsdc.Regulations,
) -> None:
    """Check that a tournament could change to these regulations.

    Raises:
        TabbitDrawMethodInUseError: If a preliminary round is drawn, and the others
            would be drawn in another way.
        TabbitBallotCountInUseError: If an elimination round is drawn, from teams that
            were ranked by how ballots are counted now.
    """
    team_count = await count_teams_at_start(session, tournament_id)
    current = await get_draw_schedule(session, tournament_id)
    is_changing = regulations.draw_method.schedule(team_count) != current
    if is_changing and await is_any_round_drawn(
        session, tournament_id, RoundKind.PRELIMINARY
    ):
        raise TabbitDrawMethodInUseError
    saved = await get_regulations(session, tournament_id)
    is_recounting = regulations.ballot_count != saved.ballot_count
    if is_recounting and await is_any_round_drawn(
        session,
        tournament_id,
        RoundKind.ELIMINATION,
    ):
        raise TabbitBallotCountInUseError


async def count_teams_at_start(session: AsyncSession, tournament_id: int) -> int:
    """Count the teams that a tournament started with, or would if it did so now.

    It starts when the first draw is made. A team that has withdrawn from all of the
    preliminary rounds is not one of them.
    """
    start_model = await session.get(models.WsdcStart, tournament_id)
    is_started = await is_any_round_drawn(session, tournament_id, RoundKind.PRELIMINARY)
    if start_model is not None and is_started:
        return start_model.team_count

    first_round_id = (
        select(models.Round.id)
        .where(
            models.Round.tournament_id == tournament_id,
            models.Round.kind == RoundKind.PRELIMINARY,
        )
        .order_by(models.Round.sequence)
        .limit(1)
        .scalar_subquery()
    )
    misses_every_round = exists().where(
        models.TeamWithdrawal.team_id == models.Team.id,
        models.TeamWithdrawal.round_id == first_round_id,
    )
    counts = await session.scalars(
        select(func.count(models.Team.id)).where(
            models.Team.tournament_id == tournament_id,
            models.Team.kind == TeamKind.COMPETING,
            ~misses_every_round,
        ),
    )
    return counts.one()


async def record_start(session: AsyncSession, tournament_id: int) -> None:
    """Record how many teams a tournament started with, if this is its first draw."""
    team_count = await count_teams_at_start(session, tournament_id)
    await session.merge(
        models.WsdcStart(
            tournament_id=tournament_id,
            format=Format.WSDC,
            team_count=team_count,
        ),
    )


async def check_panel_decision(
    session: AsyncSession,
    details: DebateDetails,
    decision: wsdc.PanelDecision,
) -> None:
    """Check a decision against the teams' speakers and the judges on the debate.

    Raises:
        TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
            spoke for.
        TabbitJudgesWithoutVoteError: If a judge who has no vote in the debate is said
            to have given a ballot, or to have been absent when its last result did not
            say so.
        TabbitJudgesWithoutBallotError: If a judge who has a vote is said to have done
            neither.
    """
    for side, speakers in decision.speakers.by_side().items():
        on_team = details.teams[side].speaker_ids
        check_speakers(speakers.announced, on_team=on_team)

    with_vote = await _list_judges_with_vote(session, details.id)
    match details.result:
        case wsdc.PanelDecision(absent=absent):
            newly_absent = decision.absent - absent
        case _:
            newly_absent = decision.absent
    without_vote = (decision.by_judge.keys() | newly_absent) - with_vote
    if len(without_vote) > 0:
        raise TabbitJudgesWithoutVoteError(without_vote)
    without_ballot = with_vote - decision.by_judge.keys() - decision.absent
    if len(without_ballot) > 0:
        raise TabbitJudgesWithoutBallotError(without_ballot)


def new_result(details: DebateDetails, result: wsdc.Result) -> models.DebateResult:
    match result:
        case wsdc.PanelDecision():
            return models.WsdcPanelDecision.from_domain(
                details.round.tournament_id,
                details.id,
                details.round.kind,
                {side: details.teams[side].id for side in wsdc.Side},
                result,
            )
        case wsdc.Walkover():
            return models.WsdcWalkover(
                debate_id=details.id,
                round_kind=details.round.kind,
                format=Format.WSDC,
                absent_teams=[
                    models.WsdcAbsentTeam(team_id=team_id) for team_id in result.absent
                ],
            )
        case _:  # pragma: no cover
            assert_never(result)


async def _list_judges_with_vote(session: AsyncSession, debate_id: int) -> set[JudgeId]:
    seat_rows = await session.execute(
        select(models.DebateJudge.judge_id, models.DebateJudge.role).where(
            models.DebateJudge.debate_id == debate_id,
        ),
    )
    return {JudgeId(judge_id) for judge_id, role in seat_rows if role.has_vote}


async def list_speakers_in_results(session: AsyncSession, team_id: int) -> set[int]:
    speaker_ids = await session.scalars(
        select(models.WsdcAnnouncedSpeaker.speaker_id).where(
            models.WsdcAnnouncedSpeaker.team_id == team_id,
        ),
    )
    return set(speaker_ids)
