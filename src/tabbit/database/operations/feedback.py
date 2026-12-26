from typing import assert_never
from typing import final

from sqlalchemy import ColumnElement
from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy import union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import joinedload

from tabbit.database import models
from tabbit.database.operations.round import round_order
from tabbit.database.schemas.feedback import FeedbackContent
from tabbit.database.schemas.feedback import FeedbackFromJudge
from tabbit.database.schemas.feedback import FeedbackFromTeam
from tabbit.database.schemas.feedback import FeedbackScores
from tabbit.database.schemas.feedback import MissingFeedback
from tabbit.debating import feedback
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.exceptions import TabbitError


@final
class TabbitGiverNotInDebateError(TabbitError):
    pass


@final
class TabbitJudgeNotOnDebateError(TabbitError):
    pass


@final
class TabbitFeedbackNotTakenError(TabbitError):
    pass


async def get_feedback_expectations(
    session: AsyncSession,
    tournament_id: int,
) -> FeedbackExpectations:
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    return tournament_model.feedback_expectations()


async def set_feedback_expectations(
    session: AsyncSession,
    tournament_id: int,
    expectations: FeedbackExpectations,
) -> None:
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    tournament_model.set_feedback_expectations(expectations)
    await session.flush()


async def list_paths_in_debate(session: AsyncSession, debate_id: int) -> list[Path]:
    debate = await _load_debate(session, debate_id)
    expectations = await _get_expectations_for_debate(session, debate_id)
    return expectations.taken(debate)


async def get_feedback_from_team(
    session: AsyncSession,
    debate_id: int,
    *,
    team_id: int,
    judge_id: int,
) -> FeedbackFromTeam | None:
    is_this_piece = and_(
        models.FeedbackFromTeam.debate_id == debate_id,
        models.FeedbackFromTeam.team_id == team_id,
        models.FeedbackFromTeam.judge_id == judge_id,
    )
    pieces = await _list_feedback_from_teams(session, is_this_piece)
    if len(pieces) == 0:
        return None

    return pieces[0]


async def get_feedback_from_judge(
    session: AsyncSession,
    debate_id: int,
    *,
    giver_id: int,
    judge_id: int,
) -> FeedbackFromJudge | None:
    is_this_piece = and_(
        models.FeedbackFromJudge.debate_id == debate_id,
        models.FeedbackFromJudge.giver_id == giver_id,
        models.FeedbackFromJudge.judge_id == judge_id,
    )
    pieces = await _list_feedback_from_judges(session, is_this_piece)
    if len(pieces) == 0:
        return None

    return pieces[0]


async def save_feedback(
    session: AsyncSession,
    debate_id: int,
    path: Path,
    content: FeedbackContent,
) -> None:
    """Save feedback on a judge, in place of the giver's earlier piece on them.

    Raises:
        TabbitGiverNotInDebateError: If the giver is not in the debate.
        TabbitJudgeNotOnDebateError: If the judge is not on the debate.
        TabbitFeedbackNotTakenError: If the tournament does not take the feedback.
    """
    debate = await _load_debate(session, debate_id)
    if not debate.has(path.giver):
        raise TabbitGiverNotInDebateError

    if path.judge_id not in debate.roles:
        raise TabbitJudgeNotOnDebateError

    expectations = await _get_expectations_for_debate(session, debate_id)
    if expectations.for_path(path, debate) == Expectation.NOT_TAKEN:
        raise TabbitFeedbackNotTakenError

    match path.giver:
        case FromTeam(team_id=team_id):
            feedback_model = models.FeedbackFromTeam(
                debate_id=debate_id,
                team_id=team_id,
                judge_id=path.judge_id,
                score=content.score,
                comments=content.comments,
            )
        case FromJudge(judge_id=giver_id):
            feedback_model = models.FeedbackFromJudge(
                debate_id=debate_id,
                giver_id=giver_id,
                judge_id=path.judge_id,
                score=content.score,
                comments=content.comments,
            )
        case _:  # pragma: no cover
            assert_never(path.giver)
    await session.merge(feedback_model)
    await session.flush()


async def delete_feedback_from_team(
    session: AsyncSession,
    debate_id: int,
    *,
    team_id: int,
    judge_id: int,
) -> int | None:
    return await session.scalar(
        delete(models.FeedbackFromTeam)
        .where(
            models.FeedbackFromTeam.debate_id == debate_id,
            models.FeedbackFromTeam.team_id == team_id,
            models.FeedbackFromTeam.judge_id == judge_id,
        )
        .returning(models.FeedbackFromTeam.judge_id),
    )


async def delete_feedback_from_judge(
    session: AsyncSession,
    debate_id: int,
    *,
    giver_id: int,
    judge_id: int,
) -> int | None:
    return await session.scalar(
        delete(models.FeedbackFromJudge)
        .where(
            models.FeedbackFromJudge.debate_id == debate_id,
            models.FeedbackFromJudge.giver_id == giver_id,
            models.FeedbackFromJudge.judge_id == judge_id,
        )
        .returning(models.FeedbackFromJudge.judge_id),
    )


async def list_feedback_from_teams_in_debate(
    session: AsyncSession,
    debate_id: int,
) -> list[FeedbackFromTeam]:
    is_in_debate = models.FeedbackFromTeam.debate_id == debate_id
    return await _list_feedback_from_teams(session, is_in_debate)


async def list_feedback_from_judges_in_debate(
    session: AsyncSession,
    debate_id: int,
) -> list[FeedbackFromJudge]:
    is_in_debate = models.FeedbackFromJudge.debate_id == debate_id
    return await _list_feedback_from_judges(session, is_in_debate)


async def list_feedback_from_teams_in_round(
    session: AsyncSession,
    round_id: int,
) -> list[FeedbackFromTeam]:
    is_in_round = models.Round.id == round_id
    return await _list_feedback_from_teams(session, is_in_round)


async def list_feedback_from_judges_in_round(
    session: AsyncSession,
    round_id: int,
) -> list[FeedbackFromJudge]:
    is_in_round = models.Round.id == round_id
    return await _list_feedback_from_judges(session, is_in_round)


async def list_feedback_from_teams_on_judge(
    session: AsyncSession,
    judge_id: int,
) -> list[FeedbackFromTeam]:
    is_on_judge = models.FeedbackFromTeam.judge_id == judge_id
    return await _list_feedback_from_teams(session, is_on_judge)


async def list_feedback_from_judges_on_judge(
    session: AsyncSession,
    judge_id: int,
) -> list[FeedbackFromJudge]:
    is_on_judge = models.FeedbackFromJudge.judge_id == judge_id
    return await _list_feedback_from_judges(session, is_on_judge)


async def list_feedback_given_by_judge(
    session: AsyncSession,
    judge_id: int,
) -> list[FeedbackFromJudge]:
    is_from_judge = models.FeedbackFromJudge.giver_id == judge_id
    return await _list_feedback_from_judges(session, is_from_judge)


async def list_feedback_scores(
    session: AsyncSession,
    tournament_id: int,
) -> dict[int, FeedbackScores]:
    judge_id_rows = await session.scalars(
        select(models.Judge.id).where(models.Judge.tournament_id == tournament_id),
    )
    judge_ids = judge_id_rows.all()
    scores_from_teams: dict[int, list[int]] = {judge_id: [] for judge_id in judge_ids}
    scores_from_judges: dict[int, list[int]] = {judge_id: [] for judge_id in judge_ids}
    is_in_tournament = models.Tournament.id == tournament_id
    from_teams = await _list_feedback_from_teams(session, is_in_tournament)
    for piece in from_teams:
        if piece.is_taken:
            scores_from_teams[piece.judge_id].append(piece.score)

    from_judges = await _list_feedback_from_judges(session, is_in_tournament)
    for piece in from_judges:
        if piece.is_taken:
            scores_from_judges[piece.judge_id].append(piece.score)

    return {
        judge_id: FeedbackScores(
            from_teams=scores_from_teams[judge_id],
            from_judges=scores_from_judges[judge_id],
        )
        for judge_id in judge_ids
    }


async def list_judges_with_feedback(
    session: AsyncSession,
    round_id: int,
) -> set[JudgeId]:
    """List the judges who have given or received feedback in a round."""
    is_in_round = models.DebateJudge.round_id == round_id
    judge_ids = await session.scalars(
        union(
            select(models.FeedbackFromTeam.judge_id)
            .join(models.FeedbackFromTeam.seat)
            .where(is_in_round),
            select(models.FeedbackFromJudge.judge_id)
            .join(models.FeedbackFromJudge.seat)
            .where(is_in_round),
            select(models.FeedbackFromJudge.giver_id)
            .join(models.FeedbackFromJudge.giver_seat)
            .where(is_in_round),
        ),
    )
    return {JudgeId(judge_id) for judge_id in judge_ids}


async def list_missing_feedback(
    session: AsyncSession,
    round_id: int,
) -> list[MissingFeedback]:
    """List the feedback that is owed in a round and has not been given.

    The debates are in the order of the tournament's list of rooms.
    """
    round_model = await session.get_one(models.Round, round_id)
    tournament_model = await session.get_one(
        models.Tournament,
        round_model.tournament_id,
    )
    expectations = tournament_model.feedback_expectations()
    debates = await _load_debates(session, models.Debate.round_id == round_id)
    from_teams = await list_feedback_from_teams_in_round(session, round_id)
    from_judges = await list_feedback_from_judges_in_round(session, round_id)
    given: dict[int, set[Path]] = {debate_id: set() for debate_id in debates}
    for piece in [*from_teams, *from_judges]:
        given[piece.debate_id].add(piece.path)
    return [
        MissingFeedback(debate_id=debate_id, owed=owed)
        for debate_id, debate in debates.items()
        for owed in expectations.missing(debate, given[debate_id])
    ]


async def list_missing_feedback_in_debate(
    session: AsyncSession,
    debate_id: int,
) -> list[MissingFeedback]:
    debate = await _load_debate(session, debate_id)
    expectations = await _get_expectations_for_debate(session, debate_id)
    from_teams = await list_feedback_from_teams_in_debate(session, debate_id)
    from_judges = await list_feedback_from_judges_in_debate(session, debate_id)
    given = [piece.path for piece in [*from_teams, *from_judges]]
    return [
        MissingFeedback(debate_id=debate_id, owed=owed)
        for owed in expectations.missing(debate, given)
    ]


async def _get_expectations_for_debate(
    session: AsyncSession,
    debate_id: int,
) -> FeedbackExpectations:
    tournament_models = await session.scalars(
        select(models.Tournament)
        .join(models.Round, models.Round.tournament_id == models.Tournament.id)
        .join(models.Debate, models.Debate.round_id == models.Round.id)
        .where(models.Debate.id == debate_id),
    )
    return tournament_models.one().feedback_expectations()


async def _load_debate(session: AsyncSession, debate_id: int) -> feedback.Debate:
    debates = await _load_debates(session, models.Debate.id == debate_id)
    return debates[debate_id]


async def _load_debates(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> dict[int, feedback.Debate]:
    """Load debates by ID, in the order of the tournament's list of rooms."""
    team_rows = await session.execute(
        select(models.DebateTeam.debate_id, models.DebateTeam.team_id)
        .join(models.Debate, models.Debate.id == models.DebateTeam.debate_id)
        .where(is_wanted),
    )
    team_ids: dict[int, list[int]] = {}
    for debate_id, team_id in team_rows:
        team_ids.setdefault(debate_id, []).append(team_id)

    seat_rows = await session.execute(
        select(
            models.DebateJudge.debate_id,
            models.DebateJudge.judge_id,
            models.DebateJudge.role,
        )
        .join(models.Debate, models.Debate.id == models.DebateJudge.debate_id)
        .where(is_wanted),
    )
    roles: dict[int, dict[JudgeId, JudgeRole]] = {}
    for debate_id, judge_id, role in seat_rows:
        roles.setdefault(debate_id, {})[JudgeId(judge_id)] = role

    debate_rows = await session.execute(
        select(
            models.Debate.id,
            models.Debate.ballot_revision,
            models.Round.kind,
            models.Round.adjudication,
        )
        .join(models.Debate.round)
        .join(models.Debate.debate_room)
        .join(models.DebateRoom.room)
        .where(is_wanted)
        .order_by(models.Room.sequence),
    )
    return {
        debate_id: feedback.Debate(
            team_ids=team_ids[debate_id],
            roles=roles.get(debate_id, {}),
            round_kind=round_kind,
            adjudication=adjudication,
            has_ballot=ballot_revision > 0,
        )
        for debate_id, ballot_revision, round_kind, adjudication in debate_rows
    }


async def _list_feedback_from_teams(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[FeedbackFromTeam]:
    """List the teams' feedback that a condition picks.

    The condition is on the feedback, its round, or its tournament. The feedback is
    in the order that the rounds are held, and then the order of the tournament's
    list of rooms.
    """
    rows = await session.execute(
        select(models.FeedbackFromTeam, models.Round.adjudication, models.Tournament)
        .join(models.FeedbackFromTeam.seat)
        .join(models.Round, models.Round.id == models.DebateJudge.round_id)
        .join(models.Tournament, models.Tournament.id == models.Round.tournament_id)
        .join(
            models.DebateRoom,
            models.DebateRoom.debate_id == models.DebateJudge.debate_id,
        )
        .join(models.DebateRoom.room)
        .options(contains_eager(models.FeedbackFromTeam.seat))
        .where(is_wanted)
        .order_by(
            *round_order(),
            models.Room.sequence,
            models.FeedbackFromTeam.team_id,
            models.FeedbackFromTeam.judge_id,
        ),
    )
    pieces: list[FeedbackFromTeam] = []
    for feedback_model, adjudication, tournament_model in rows:
        expectations = tournament_model.feedback_expectations()
        expectation = expectations.team_on_judge(feedback_model.seat.role, adjudication)
        is_taken = expectation != Expectation.NOT_TAKEN
        pieces.append(feedback_model.to_schema(is_taken=is_taken))
    return pieces


async def _list_feedback_from_judges(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[FeedbackFromJudge]:
    """List the judges' feedback that a condition picks.

    The condition is on the feedback, its round, or its tournament. The feedback is
    in the order that the rounds are held, and then the order of the tournament's
    list of rooms.
    """
    rows = await session.execute(
        select(models.FeedbackFromJudge, models.Tournament)
        .join(models.FeedbackFromJudge.seat)
        .join(models.Round, models.Round.id == models.DebateJudge.round_id)
        .join(models.Tournament, models.Tournament.id == models.Round.tournament_id)
        .join(
            models.DebateRoom,
            models.DebateRoom.debate_id == models.DebateJudge.debate_id,
        )
        .join(models.DebateRoom.room)
        .options(
            contains_eager(models.FeedbackFromJudge.seat),
            joinedload(models.FeedbackFromJudge.giver_seat),
        )
        .where(is_wanted)
        .order_by(
            *round_order(),
            models.Room.sequence,
            models.FeedbackFromJudge.giver_id,
            models.FeedbackFromJudge.judge_id,
        ),
    )
    pieces: list[FeedbackFromJudge] = []
    for feedback_model, tournament_model in rows:
        expectations = tournament_model.feedback_expectations()
        giver_role = feedback_model.giver_seat.role
        expectation = expectations.judge_on_judge(giver_role, feedback_model.seat.role)
        is_taken = expectation != Expectation.NOT_TAKEN
        pieces.append(feedback_model.to_schema(is_taken=is_taken))
    return pieces
