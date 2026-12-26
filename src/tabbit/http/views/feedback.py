import http
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import Self
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Json

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import feedback as crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import panel as panel_crud
from tabbit.database.operations.feedback import TabbitFeedbackNotTakenError
from tabbit.database.operations.feedback import TabbitGiverNotInDebateError
from tabbit.database.operations.feedback import TabbitJudgeNotOnDebateError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.feedback import FeedbackContent
from tabbit.database.schemas.feedback import FeedbackFromJudge
from tabbit.database.schemas.feedback import FeedbackFromTeam
from tabbit.database.schemas.feedback import MissingFeedback
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import Result
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import Giver
from tabbit.debating.feedback import OwedByJudge
from tabbit.debating.feedback import OwedByTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.feedback import Comments
from tabbit.http.api.schemas.feedback import PathInDebate
from tabbit.http.api.schemas.feedback import path_from_domain
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeScore
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

feedback_router: Final = APIRouter(prefix="/tournaments/{slug}")


@final
class FeedbackExpectationsForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_teams: Expectation
    chair_on_panellist: Expectation
    chair_on_trainee: Expectation
    panellist_on_chair: Expectation
    panellist_on_panellist: Expectation
    panellist_on_trainee: Expectation
    trainee_on_chair: Expectation
    trainee_on_panellist: Expectation
    trainee_on_trainee: Expectation

    def to_domain(self) -> FeedbackExpectations:
        return FeedbackExpectations(
            from_teams=self.from_teams,
            chair_on_panellist=self.chair_on_panellist,
            chair_on_trainee=self.chair_on_trainee,
            panellist_on_chair=self.panellist_on_chair,
            panellist_on_panellist=self.panellist_on_panellist,
            panellist_on_trainee=self.panellist_on_trainee,
            trainee_on_chair=self.trainee_on_chair,
            trainee_on_panellist=self.trainee_on_panellist,
            trainee_on_trainee=self.trainee_on_trainee,
        )


@final
class FeedbackForm(BaseModel):
    """`path` is one of the choices that the page offered, which the form sends back."""

    model_config = ConfigDict(extra="forbid")

    path: Json[PathInDebate]
    score: JudgeScore
    comments: Comments = ""


@final
@dataclass(frozen=True, slots=True)
class ShownFromTeam:
    """A team's feedback, with what its IDs stand for.

    `results` has the results of its debate by team ID, if that is a preliminary one
    with a ballot.
    """

    piece: FeedbackFromTeam
    debate: DebateDetails
    team: TeamDetails
    judge: Judge
    results: Mapping[int, Result]


@final
@dataclass(frozen=True, slots=True)
class ShownFromJudge:
    piece: FeedbackFromJudge
    debate: DebateDetails
    giver: Judge
    judge: Judge


def show_feedback_from_teams(
    pieces: Sequence[FeedbackFromTeam],
    debates: Sequence[DebateDetails],
    judges: Sequence[Judge],
) -> list[ShownFromTeam]:
    debate_of = {details.id: details for details in debates}
    judge_of = {judge.id: judge for judge in judges}
    team_of = {team.id: team for details in debates for team in details.teams.values()}
    results_of = {
        details.id: details.debate.results()
        for details in debates
        if isinstance(details.debate, DecidedPreliminaryDebate)
    }
    return [
        ShownFromTeam(
            piece=piece,
            debate=debate_of[piece.debate_id],
            team=team_of[piece.team_id],
            judge=judge_of[piece.judge_id],
            results=results_of.get(piece.debate_id, {}),
        )
        for piece in pieces
    ]


def show_feedback_from_judges(
    pieces: Sequence[FeedbackFromJudge],
    debates: Sequence[DebateDetails],
    judges: Sequence[Judge],
) -> list[ShownFromJudge]:
    debate_of = {details.id: details for details in debates}
    judge_of = {judge.id: judge for judge in judges}
    return [
        ShownFromJudge(
            piece=piece,
            debate=debate_of[piece.debate_id],
            giver=judge_of[piece.giver_id],
            judge=judge_of[piece.judge_id],
        )
        for piece in pieces
    ]


@final
@dataclass(frozen=True, slots=True)
class OwingTeam:
    debate: DebateDetails
    team: TeamDetails


@final
@dataclass(frozen=True, slots=True)
class OwingJudge:
    debate: DebateDetails
    giver: Judge
    judge: Judge


@final
@dataclass(frozen=True, slots=True)
class FeedbackToEnter:
    teams: Sequence[OwingTeam]
    judges: Sequence[OwingJudge]

    @classmethod
    def of(
        cls,
        missing: Sequence[MissingFeedback],
        debates: Sequence[DebateDetails],
        judges: Sequence[Judge],
    ) -> Self:
        debate_of = {details.id: details for details in debates}
        judge_of = {judge.id: judge for judge in judges}
        team_of = {
            team.id: team for details in debates for team in details.teams.values()
        }
        owing_teams = []
        owing_judges = []
        for entry in missing:
            details = debate_of[entry.debate_id]
            match entry.owed:
                case OwedByTeam(team_id=team_id):
                    owing_teams.append(OwingTeam(details, team_of[team_id]))
                case OwedByJudge(giver_id=giver_id, judge_id=judge_id):
                    giver = judge_of[giver_id]
                    owing_judges.append(OwingJudge(details, giver, judge_of[judge_id]))
                case _:  # pragma: no cover
                    assert_never(entry.owed)
        return cls(teams=owing_teams, judges=owing_judges)


@final
@dataclass(frozen=True, slots=True)
class PathChoice:
    path: PathInDebate
    label: str


@feedback_router.get("/feedback-expectations")
async def feedback_expectations_page(
    request: Request,
    tournament: TournamentDep,
    session: SessionDep,
) -> Response:
    feedback_expectations = await crud.get_feedback_expectations(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="feedback_expectations.html",
        context={
            "tournament": tournament,
            "feedback_expectations": feedback_expectations,
            "expectations": list(Expectation),
        },
    )


@feedback_router.post("/feedback-expectations")
async def change_feedback_expectations(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[FeedbackExpectationsForm, Form()],
    session: SessionDep,
) -> Response:
    await crud.set_feedback_expectations(session, tournament.id, form.to_domain())
    return RedirectResponse(
        request.url_for("feedback_expectations_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@feedback_router.get("/rounds/{round_id:int}/feedback")
async def round_feedback_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
    from_teams = await crud.list_feedback_from_teams_in_round(session, round_.id)
    from_judges = await crud.list_feedback_from_judges_in_round(session, round_.id)
    missing = await crud.list_missing_feedback(session, round_.id)
    return templates.TemplateResponse(
        request=request,
        name="round_feedback.html",
        context={
            "tournament": tournament,
            "round": round_,
            "debates": debates,
            "to_enter": FeedbackToEnter.of(missing, debates, judges),
            "from_teams": show_feedback_from_teams(from_teams, debates, judges),
            "from_judges": show_feedback_from_judges(from_judges, debates, judges),
        },
    )


@feedback_router.get("/debates/{debate_id:int}/feedback")
async def debate_feedback_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    session: SessionDep,
) -> Response:
    seats = await panel_crud.list_seats(session, debate.round.id)
    judges = await judge_crud.list_judges_in_tournament(session, tournament.id)
    from_teams = await crud.list_feedback_from_teams_in_debate(session, debate.id)
    from_judges = await crud.list_feedback_from_judges_in_debate(session, debate.id)
    missing = await crud.list_missing_feedback_in_debate(session, debate.id)
    taken = await crud.list_paths_in_debate(session, debate.id)
    roles = {
        judge_id: seat.role
        for judge_id, seat in seats.items()
        if seat.debate_id == debate.id
    }
    panel = [
        (JudgeId(judge.id), f"{judge.name} ({role.value})")
        for role in JudgeRole
        for judge in judges
        if judge.id in roles and roles[JudgeId(judge.id)] == role
    ]
    team_givers = [(FromTeam(team.id), team.name) for team in debate.teams.values()]
    judge_givers = [(FromJudge(judge_id), name) for judge_id, name in panel]
    given = {piece.path for piece in [*from_teams, *from_judges]}
    not_given = [path for path in taken if path not in given]
    return templates.TemplateResponse(
        request=request,
        name="debate_feedback.html",
        context={
            "tournament": tournament,
            "details": debate,
            "from_teams": show_feedback_from_teams(from_teams, [debate], judges),
            "from_judges": show_feedback_from_judges(from_judges, [debate], judges),
            "to_enter": FeedbackToEnter.of(missing, [debate], judges),
            "team_choices": _list_choices(team_givers, panel, not_given),
            "judge_choices": _list_choices(judge_givers, panel, not_given),
            "judge_scores": JUDGE_SCORES,
        },
    )


@feedback_router.post("/debates/{debate_id:int}/feedback")
async def add_feedback(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    form: Annotated[FeedbackForm, Form()],
    session: SessionDep,
) -> Response:
    """Save a piece of feedback that the debate does not have, as the page offered."""
    path = form.path.to_domain()
    from_teams = await crud.list_feedback_from_teams_in_debate(session, debate.id)
    from_judges = await crud.list_feedback_from_judges_in_debate(session, debate.id)
    if any(piece.path == path for piece in [*from_teams, *from_judges]):
        raise HTTPException(http.HTTPStatus.CONFLICT)

    content = FeedbackContent(score=form.score, comments=form.comments)
    try:
        await crud.save_feedback(session, debate.id, path, content)
    except (
        TabbitGiverNotInDebateError,
        TabbitJudgeNotOnDebateError,
        TabbitFeedbackNotTakenError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return _go_to_debate_feedback(request, tournament.slug, debate)


@feedback_router.post(
    "/debates/{debate_id:int}/feedback-from-teams/{team_id:int}/{judge_id:int}/delete",
)
async def remove_feedback_from_team(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    team_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    await crud.delete_feedback_from_team(
        session,
        debate.id,
        team_id=team_id,
        judge_id=judge_id,
    )
    return _go_to_debate_feedback(request, tournament.slug, debate)


@feedback_router.post(
    "/debates/{debate_id:int}/feedback-from-judges/{giver_id:int}/{judge_id:int}/delete",
)
async def remove_feedback_from_judge(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    giver_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    await crud.delete_feedback_from_judge(
        session,
        debate.id,
        giver_id=giver_id,
        judge_id=judge_id,
    )
    return _go_to_debate_feedback(request, tournament.slug, debate)


def _list_choices(
    givers: Sequence[tuple[Giver, str]],
    panel: Sequence[tuple[JudgeId, str]],
    not_given: Collection[Path],
) -> list[PathChoice]:
    """List the feedback that named givers have still to give on a panel, by name."""
    return [
        PathChoice(
            path=path_from_domain(Path(giver, judge_id)),
            label=f"{giver_name} on {judge_name}",
        )
        for giver, giver_name in givers
        for judge_id, judge_name in panel
        if Path(giver, judge_id) in not_given
    ]


def _go_to_debate_feedback(
    request: Request,
    slug: str,
    debate: DebateDetails,
) -> Response:
    return RedirectResponse(
        request.url_for("debate_feedback_page", slug=slug, debate_id=debate.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
