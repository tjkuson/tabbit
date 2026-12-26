import http
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import feedback as crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations import tournament as tournament_crud
from tabbit.database.operations.feedback import TabbitFeedbackNotTakenError
from tabbit.database.operations.feedback import TabbitGiverNotInDebateError
from tabbit.database.operations.feedback import TabbitJudgeNotOnDebateError
from tabbit.database.session import SessionDep
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JudgeId
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import FeedbackNotTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.feedback import FeedbackContent
from tabbit.http.api.schemas.feedback import FeedbackExpectations
from tabbit.http.api.schemas.feedback import FeedbackFromJudge
from tabbit.http.api.schemas.feedback import FeedbackFromTeam
from tabbit.http.api.schemas.feedback import FeedbackScores
from tabbit.http.api.schemas.feedback import MissingFeedback
from tabbit.http.api.schemas.feedback import PathInDebate
from tabbit.http.api.schemas.feedback import missing_feedback_from_schema
from tabbit.http.api.schemas.feedback import path_from_domain
from tabbit.http.api.schemas.fields import PositiveInt64

feedback_router: Final = APIRouter(tags=[Tags.FEEDBACK])


@feedback_router.get(
    "/tournaments/{tournament_id}/feedback-expectations",
    responses=not_found_response("tournament"),
)
async def get_feedback_expectations(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> FeedbackExpectations:
    if await tournament_crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    expectations = await crud.get_feedback_expectations(session, tournament_id)
    return FeedbackExpectations.from_domain(expectations)


@feedback_router.put(
    "/tournaments/{tournament_id}/feedback-expectations",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tournament"),
)
async def put_feedback_expectations(
    tournament_id: PositiveInt64,
    expectations: FeedbackExpectations,
    session: SessionDep,
) -> None:
    """Choose who gives feedback on whom. Feedback that was saved stays."""
    if await tournament_crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    await crud.set_feedback_expectations(
        session,
        tournament_id,
        expectations.to_domain(),
    )


@feedback_router.get(
    "/tournaments/{tournament_id}/feedback-scores",
    responses=not_found_response("tournament"),
)
async def list_feedback_scores(
    tournament_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackScores]:
    """List the scores that feedback gave each judge, in order of judge ID.

    A judge's scores are in the order that the rounds are held.
    """
    if await tournament_crud.get_tournament(session, tournament_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tournament not found.")

    scores = await crud.list_feedback_scores(session, tournament_id)
    return [
        FeedbackScores(
            judge_id=judge_id,
            from_teams=list(judge_scores.from_teams),
            from_judges=list(judge_scores.from_judges),
        )
        for judge_id, judge_scores in sorted(scores.items())
    ]


@feedback_router.get(
    "/debates/{debate_id}/feedback-paths",
    responses=not_found_response("debate"),
)
async def list_paths_in_debate(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> list[PathInDebate]:
    """List who can give feedback on whom in a debate, teams and then judges."""
    if await debate_crud.get_debate(session, debate_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    paths = await crud.list_paths_in_debate(session, debate_id)
    return [path_from_domain(path) for path in paths]


@feedback_router.get(
    "/debates/{debate_id}/feedback-from-teams/{team_id}/{judge_id}",
    responses=not_found_response("feedback"),
)
async def get_feedback_from_team(
    debate_id: PositiveInt64,
    team_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> FeedbackFromTeam:
    piece = await crud.get_feedback_from_team(
        session,
        debate_id,
        team_id=team_id,
        judge_id=judge_id,
    )
    if piece is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")

    return FeedbackFromTeam.from_schema(piece)


@feedback_router.put(
    "/debates/{debate_id}/feedback-from-teams/{team_id}/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("debate, team, or judge")
    | conflict_response(FeedbackNotTaken)
    | {
        http.HTTPStatus.CREATED: {
            "description": "The team had no feedback on the judge.",
        },
    },
)
async def put_feedback_from_team(
    debate_id: PositiveInt64,
    team_id: PositiveInt64,
    judge_id: PositiveInt64,
    content: FeedbackContent,
    session: SessionDep,
) -> Response:
    """Save a team's feedback on a judge who delivered the adjudication.

    It replaces any feedback that the team gave on the judge in the debate.
    """
    if await debate_crud.get_debate(session, debate_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    replaced = await crud.get_feedback_from_team(
        session,
        debate_id,
        team_id=team_id,
        judge_id=judge_id,
    )
    path = Path(FromTeam(team_id), JudgeId(judge_id))
    try:
        await crud.save_feedback(session, debate_id, path, content.to_schema())
    except TabbitGiverNotInDebateError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Team not found.") from exc
    except TabbitJudgeNotOnDebateError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.") from exc
    except TabbitFeedbackNotTakenError as exc:
        raise RefusalError(FeedbackNotTaken()) from exc

    return Response(
        status_code=http.HTTPStatus.CREATED
        if replaced is None
        else http.HTTPStatus.NO_CONTENT,
    )


@feedback_router.delete(
    "/debates/{debate_id}/feedback-from-teams/{team_id}/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("feedback"),
)
async def delete_feedback_from_team(
    debate_id: PositiveInt64,
    team_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await crud.delete_feedback_from_team(
        session,
        debate_id,
        team_id=team_id,
        judge_id=judge_id,
    )
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")


@feedback_router.get(
    "/debates/{debate_id}/feedback-from-judges/{giver_id}/{judge_id}",
    responses=not_found_response("feedback"),
)
async def get_feedback_from_judge(
    debate_id: PositiveInt64,
    giver_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> FeedbackFromJudge:
    piece = await crud.get_feedback_from_judge(
        session,
        debate_id,
        giver_id=giver_id,
        judge_id=judge_id,
    )
    if piece is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")

    return FeedbackFromJudge.from_schema(piece)


@feedback_router.put(
    "/debates/{debate_id}/feedback-from-judges/{giver_id}/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("debate, giver, or judge")
    | conflict_response(FeedbackNotTaken)
    | {
        http.HTTPStatus.CREATED: {
            "description": "The giver had no feedback on the judge.",
        },
    },
)
async def put_feedback_from_judge(
    debate_id: PositiveInt64,
    giver_id: PositiveInt64,
    judge_id: PositiveInt64,
    content: FeedbackContent,
    session: SessionDep,
) -> Response:
    """Save a judge's feedback on another judge of their debate.

    It replaces any feedback that the giver gave on the judge in the debate.
    """
    if await debate_crud.get_debate(session, debate_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    replaced = await crud.get_feedback_from_judge(
        session,
        debate_id,
        giver_id=giver_id,
        judge_id=judge_id,
    )
    path = Path(FromJudge(JudgeId(giver_id)), JudgeId(judge_id))
    try:
        await crud.save_feedback(session, debate_id, path, content.to_schema())
    except TabbitGiverNotInDebateError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Giver not found.") from exc
    except TabbitJudgeNotOnDebateError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.") from exc
    except TabbitFeedbackNotTakenError as exc:
        raise RefusalError(FeedbackNotTaken()) from exc

    return Response(
        status_code=http.HTTPStatus.CREATED
        if replaced is None
        else http.HTTPStatus.NO_CONTENT,
    )


@feedback_router.delete(
    "/debates/{debate_id}/feedback-from-judges/{giver_id}/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("feedback"),
)
async def delete_feedback_from_judge(
    debate_id: PositiveInt64,
    giver_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    deleted_id = await crud.delete_feedback_from_judge(
        session,
        debate_id,
        giver_id=giver_id,
        judge_id=judge_id,
    )
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Feedback not found.")


@feedback_router.get(
    "/debates/{debate_id}/feedback-from-teams",
    responses=not_found_response("debate"),
)
async def list_feedback_from_teams_in_debate(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromTeam]:
    """List the feedback from teams in a debate, in order of team ID."""
    if await debate_crud.get_debate(session, debate_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    pieces = await crud.list_feedback_from_teams_in_debate(session, debate_id)
    return [FeedbackFromTeam.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/debates/{debate_id}/feedback-from-judges",
    responses=not_found_response("debate"),
)
async def list_feedback_from_judges_in_debate(
    debate_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromJudge]:
    """List the feedback from judges in a debate, in order of the giver's ID."""
    if await debate_crud.get_debate(session, debate_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Debate not found.")

    pieces = await crud.list_feedback_from_judges_in_debate(session, debate_id)
    return [FeedbackFromJudge.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/rounds/{round_id}/feedback-from-teams",
    responses=not_found_response("round"),
)
async def list_feedback_from_teams_in_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromTeam]:
    """List the feedback from teams in a round, in the order of the list of rooms."""
    if await round_crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    pieces = await crud.list_feedback_from_teams_in_round(session, round_id)
    return [FeedbackFromTeam.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/rounds/{round_id}/feedback-from-judges",
    responses=not_found_response("round"),
)
async def list_feedback_from_judges_in_round(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromJudge]:
    """List the feedback from judges in a round, in the order of the list of rooms."""
    if await round_crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    pieces = await crud.list_feedback_from_judges_in_round(session, round_id)
    return [FeedbackFromJudge.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/rounds/{round_id}/missing-feedback",
    responses=not_found_response("round"),
)
async def list_missing_feedback(
    round_id: PositiveInt64,
    session: SessionDep,
) -> list[MissingFeedback]:
    """List the feedback that is owed in a round and has not been given.

    Feedback is owed once a debate in a preliminary round has its ballot. A team
    owes one piece, and none in a round with closed adjudication.
    """
    if await round_crud.get_round(session, round_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Round not found.")

    missing = await crud.list_missing_feedback(session, round_id)
    return [missing_feedback_from_schema(owed) for owed in missing]


@feedback_router.get(
    "/judges/{judge_id}/feedback-from-teams",
    responses=not_found_response("judge"),
)
async def list_feedback_from_teams_on_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromTeam]:
    """List the feedback from teams on a judge, in the order the rounds are held."""
    if await judge_crud.get_judge(session, judge_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    pieces = await crud.list_feedback_from_teams_on_judge(session, judge_id)
    return [FeedbackFromTeam.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/judges/{judge_id}/feedback-from-judges",
    responses=not_found_response("judge"),
)
async def list_feedback_from_judges_on_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromJudge]:
    """List the feedback from judges on a judge, in the order the rounds are held."""
    if await judge_crud.get_judge(session, judge_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    pieces = await crud.list_feedback_from_judges_on_judge(session, judge_id)
    return [FeedbackFromJudge.from_schema(piece) for piece in pieces]


@feedback_router.get(
    "/judges/{judge_id}/feedback-given",
    responses=not_found_response("judge"),
)
async def list_feedback_given_by_judge(
    judge_id: PositiveInt64,
    session: SessionDep,
) -> list[FeedbackFromJudge]:
    """List the feedback that a judge gave, in the order the rounds are held."""
    if await judge_crud.get_judge(session, judge_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Judge not found.")

    pieces = await crud.list_feedback_given_by_judge(session, judge_id)
    return [FeedbackFromJudge.from_schema(piece) for piece in pieces]
