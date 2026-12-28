from typing import assert_never
from typing import final

from sqlalchemy import ColumnElement
from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy import union
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.debate import TabbitDebateNotFoundError
from tabbit.database.operations.debate import is_debate
from tabbit.database.operations.round import round_order
from tabbit.database.schemas.feedback import Feedback
from tabbit.database.schemas.feedback import FeedbackCreate
from tabbit.database.schemas.feedback import FeedbackPatch
from tabbit.database.schemas.feedback import FeedbackScores
from tabbit.database.schemas.feedback import ListFeedbackQuery
from tabbit.database.schemas.feedback import MissingFeedback
from tabbit.debating import feedback
from tabbit.debating.debates import DebateId
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitGiverNotInDebateError(TabbitError):
    pass


@final
class TabbitJudgeNotOnDebateError(TabbitError):
    pass


@final
class TabbitFeedbackNotTakenError(TabbitError):
    pass


@final
class TabbitFeedbackAlreadyGivenError(TabbitError):
    pass


async def list_possible_feedback(session: AsyncSession, debate_id: int) -> list[Path]:
    """List the feedback that is taken in a debate and has not been given."""
    debate = await _load_debate(session, debate_id)
    expectations = await _get_expectations_for_debate(session, debate_id)
    pieces = await _load_feedback(session, models.Debate.id == debate_id)
    given = {piece.path for piece in pieces}
    return [path for path in expectations.taken(debate) if path not in given]


async def create_feedback(
    session: AsyncSession,
    feedback_create: FeedbackCreate,
) -> Feedback:
    """Save feedback on a judge.

    Raises:
        TabbitDebateNotFoundError: If the debate does not exist.
        TabbitGiverNotInDebateError: If the giver is not in the debate.
        TabbitJudgeNotOnDebateError: If the judge is not on the debate.
        TabbitFeedbackNotTakenError: If the tournament does not take the feedback.
        TabbitFeedbackAlreadyGivenError: If the giver has given feedback on the judge
            in the debate already.
    """
    debate_id = feedback_create.debate_id
    path = feedback_create.path
    if not await is_debate(session, debate_id):
        raise TabbitDebateNotFoundError

    debate = await _load_debate(session, debate_id)
    if not debate.has(path.giver):
        raise TabbitGiverNotInDebateError

    if path.judge_id not in debate.roles:
        raise TabbitJudgeNotOnDebateError

    expectations = await _get_expectations_for_debate(session, debate_id)
    if expectations.for_path(path, debate) == Expectation.NOT_TAKEN:
        raise TabbitFeedbackNotTakenError

    given = await session.scalars(
        select(models.Feedback).where(
            models.Feedback.debate_id == debate_id,
            models.Feedback.judge_id == path.judge_id,
        ),
    )
    if any(feedback_model.giver() == path.giver for feedback_model in given):
        raise TabbitFeedbackAlreadyGivenError

    match path.giver:
        case FromTeam(team_id=team_id):
            feedback_model = models.FeedbackFromTeam(
                debate_id=debate_id,
                team_id=team_id,
                judge_id=path.judge_id,
                score=feedback_create.score,
                comments=feedback_create.comments,
            )
        case FromJudge(judge_id=giver_id):
            feedback_model = models.FeedbackFromJudge(
                debate_id=debate_id,
                giver_id=giver_id,
                judge_id=path.judge_id,
                score=feedback_create.score,
                comments=feedback_create.comments,
            )
        case _:  # pragma: no cover
            assert_never(path.giver)
    session.add(feedback_model)
    await session.flush()
    return await _load_one_feedback(session, feedback_model.id)


async def get_feedback(session: AsyncSession, feedback_id: int) -> Feedback | None:
    if await session.get(models.Feedback, feedback_id) is None:
        return None

    return await _load_one_feedback(session, feedback_id)


async def list_feedback(
    session: AsyncSession,
    query: ListFeedbackQuery,
) -> list[Feedback]:
    """List a tournament's feedback, in the order that the rounds are held.

    The debates of a round are in the order of the tournament's list of rooms.
    """
    is_wanted = [models.Round.tournament_id == query.tournament_id]
    if query.round_id is not None:
        is_wanted.append(models.Round.id == query.round_id)
    if query.debate_id is not None:
        is_wanted.append(models.Debate.id == query.debate_id)
    if query.judge_id is not None:
        is_wanted.append(models.Feedback.judge_id == query.judge_id)
    if query.from_team_id is not None:
        is_wanted.append(models.FeedbackFromTeam.team_id == query.from_team_id)
    if query.from_judge_id is not None:
        is_wanted.append(models.FeedbackFromJudge.giver_id == query.from_judge_id)
    return await _load_feedback(session, and_(*is_wanted))


async def patch_feedback(
    session: AsyncSession,
    feedback_id: int,
    feedback_patch: FeedbackPatch,
) -> Feedback | None:
    feedback_model = await session.get(models.Feedback, feedback_id)
    if feedback_model is None:
        return None

    if feedback_patch.score is not Unset:
        feedback_model.score = feedback_patch.score
    if feedback_patch.comments is not Unset:
        feedback_model.comments = feedback_patch.comments
    await session.flush()
    return await _load_one_feedback(session, feedback_id)


async def delete_feedback(session: AsyncSession, feedback_id: int) -> int | None:
    return await session.scalar(
        delete(models.Feedback)
        .where(models.Feedback.id == feedback_id)
        .returning(models.Feedback.id),
    )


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
    for piece in await list_feedback(session, ListFeedbackQuery(tournament_id)):
        if not piece.is_taken:
            continue
        match piece.path.giver:
            case FromTeam():
                scores_from_teams[piece.path.judge_id].append(piece.score)
            case FromJudge():
                scores_from_judges[piece.path.judge_id].append(piece.score)
            case _:  # pragma: no cover
                assert_never(piece.path.giver)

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
    is_in_round = models.Debate.round_id == round_id
    judge_ids = await session.scalars(
        union(
            select(models.Feedback.judge_id)
            .join(models.Debate, models.Debate.id == models.Feedback.debate_id)
            .where(is_in_round),
            select(models.FeedbackFromJudge.giver_id)
            .join(models.Debate, models.Debate.id == models.FeedbackFromJudge.debate_id)
            .where(is_in_round),
        ),
    )
    return {JudgeId(judge_id) for judge_id in judge_ids}


async def has_feedback(session: AsyncSession, debate_id: int) -> bool:
    pieces = await session.scalars(
        select(exists().where(models.Feedback.debate_id == debate_id)),
    )
    return pieces.one()


async def list_debates_with_feedback(
    session: AsyncSession,
    round_id: int,
) -> set[DebateId]:
    debate_ids = await session.scalars(
        select(models.Feedback.debate_id)
        .join(models.Debate, models.Debate.id == models.Feedback.debate_id)
        .where(models.Debate.round_id == round_id),
    )
    return {DebateId(debate_id) for debate_id in debate_ids}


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
    query = ListFeedbackQuery(round_model.tournament_id, round_id=round_id)
    given: dict[int, set[Path]] = {debate_id: set() for debate_id in debates}
    for piece in await list_feedback(session, query):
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
    pieces = await _load_feedback(session, models.Debate.id == debate_id)
    given = [piece.path for piece in pieces]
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
            models.is_judge_taking_part(models.DebateJudge),
        )
        .join(models.Debate, models.Debate.id == models.DebateJudge.debate_id)
        .where(is_wanted),
    )
    roles: dict[int, dict[JudgeId, JudgeRole]] = {}
    judged_by: dict[int, set[JudgeId]] = {}
    for debate_id, judge_id, role, is_taking_part in seat_rows:
        roles.setdefault(debate_id, {})[JudgeId(judge_id)] = role
        if is_taking_part:
            judged_by.setdefault(debate_id, set()).add(JudgeId(judge_id))

    debate_rows = await session.execute(
        select(
            models.Debate.id,
            models.is_decided(),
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
            team_ids=team_ids.get(debate_id, []),
            roles=roles.get(debate_id, {}),
            judged_by=judged_by.get(debate_id, set()),
            round_kind=round_kind,
            adjudication=adjudication,
            is_decided=is_decided,
        )
        for debate_id, is_decided, round_kind, adjudication in debate_rows
    }


async def _load_one_feedback(session: AsyncSession, feedback_id: int) -> Feedback:
    pieces = await _load_feedback(session, models.Feedback.id == feedback_id)
    return pieces[0]


async def _load_feedback(
    session: AsyncSession,
    is_wanted: ColumnElement[bool],
) -> list[Feedback]:
    """Load the feedback that a condition on it, its debate, or its round picks."""
    rows = await session.execute(
        select(models.Feedback, models.Debate.round_id, models.Tournament)
        .join(models.Debate, models.Debate.id == models.Feedback.debate_id)
        .join(models.Debate.round)
        .join(models.Tournament, models.Tournament.id == models.Round.tournament_id)
        .join(models.Debate.debate_room)
        .join(models.DebateRoom.room)
        .where(is_wanted)
        .order_by(*round_order(), models.Room.sequence, models.Feedback.id),
    )
    given = [(row[0], row[1], row[2].feedback_expectations()) for row in rows]
    debate_ids = {feedback_model.debate_id for feedback_model, _, _ in given}
    debates = await _load_debates(session, models.Debate.id.in_(debate_ids))
    pieces: list[Feedback] = []
    for feedback_model, round_id, expectations in given:
        path = Path(feedback_model.giver(), JudgeId(feedback_model.judge_id))
        expectation = expectations.for_path(path, debates[feedback_model.debate_id])
        pieces.append(
            Feedback(
                id=feedback_model.id,
                round_id=round_id,
                debate_id=feedback_model.debate_id,
                path=path,
                is_taken=expectation != Expectation.NOT_TAKEN,
                score=feedback_model.score,
                comments=feedback_model.comments,
            ),
        )
    return pieces
