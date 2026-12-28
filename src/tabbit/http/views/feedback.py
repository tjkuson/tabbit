import http
from collections.abc import Collection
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
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import feedback as crud
from tabbit.database.operations import judge as judge_crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations import tournament as tournament_crud
from tabbit.database.operations.feedback import TabbitFeedbackAlreadyGivenError
from tabbit.database.operations.feedback import TabbitFeedbackNotTakenError
from tabbit.database.operations.feedback import TabbitGiverNotInDebateError
from tabbit.database.operations.feedback import TabbitJudgeNotOnDebateError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.feedback import Feedback
from tabbit.database.schemas.feedback import FeedbackCreate
from tabbit.database.schemas.feedback import ListFeedbackQuery
from tabbit.database.schemas.feedback import MissingFeedback
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.database.session import SessionDep
from tabbit.debating import feedback
from tabbit.debating.feedback import Expectation
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.feedback import FromJudge
from tabbit.debating.feedback import FromTeam
from tabbit.debating.feedback import OwedByJudge
from tabbit.debating.feedback import OwedByTeam
from tabbit.debating.feedback import Path
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.http.api.schemas.feedback import Comments
from tabbit.http.api.schemas.feedback import Giver
from tabbit.http.api.schemas.feedback import giver_from_domain
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeScore
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_results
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
class OfferedPath(BaseModel):
    """Who can give feedback on whom, as the page offers it and the form sends it."""

    model_config = ConfigDict(extra="forbid")

    giver: Giver
    judge_id: PositiveInt64

    @classmethod
    def from_domain(cls, path: Path) -> Self:
        return cls(giver=giver_from_domain(path.giver), judge_id=path.judge_id)

    def to_domain(self) -> Path:
        return Path(self.giver.to_domain(), JudgeId(self.judge_id))


@final
class FeedbackForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: Json[OfferedPath]
    score: JudgeScore
    comments: Comments = ""


@final
@dataclass(frozen=True, slots=True)
class ShownFromTeam:
    """A team's feedback, with what its IDs stand for.

    `result` says how the team did, or is blank if the debate has no result.
    """

    piece: Feedback
    debate: DebateDetails
    team: TeamDetails
    judge: Judge
    judge_role: JudgeRole
    result: str


@final
@dataclass(frozen=True, slots=True)
class ShownFromJudge:
    piece: Feedback
    debate: DebateDetails
    giver: Judge
    giver_role: JudgeRole
    judge: Judge
    judge_role: JudgeRole


@final
@dataclass(frozen=True, slots=True)
class ShownFeedback:
    from_teams: Sequence[ShownFromTeam]
    from_judges: Sequence[ShownFromJudge]

    @classmethod
    def of(
        cls,
        pieces: Sequence[Feedback],
        debates: Sequence[DebateDetails],
        judges: Sequence[Judge],
    ) -> Self:
        debate_of = {details.id: details for details in debates}
        judge_of = {judge.id: judge for judge in judges}
        team_of = {
            team.id: team for details in debates for team in details.teams.values()
        }
        results_of = {
            details.id: describe_results(details.debate) for details in debates
        }
        from_teams = []
        from_judges = []
        for piece in pieces:
            details = debate_of[piece.debate_id]
            judge_id = piece.path.judge_id
            match piece.path.giver:
                case FromTeam(team_id=team_id):
                    from_team = ShownFromTeam(
                        piece=piece,
                        debate=details,
                        team=team_of[team_id],
                        judge=judge_of[judge_id],
                        judge_role=details.judge_roles[judge_id],
                        result=results_of[details.id].get(team_id, ""),
                    )
                    from_teams.append(from_team)
                case FromJudge(judge_id=giver_id):
                    from_judge = ShownFromJudge(
                        piece=piece,
                        debate=details,
                        giver=judge_of[giver_id],
                        giver_role=details.judge_roles[giver_id],
                        judge=judge_of[judge_id],
                        judge_role=details.judge_roles[judge_id],
                    )
                    from_judges.append(from_judge)
                case _:  # pragma: no cover
                    assert_never(piece.path.giver)
        return cls(from_teams=from_teams, from_judges=from_judges)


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
    path: OfferedPath
    label: str


@feedback_router.get("/feedback-expectations")
async def feedback_expectations_page(
    request: Request,
    tournament: TournamentDep,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="feedback_expectations.html",
        context={
            "tournament": tournament,
            "feedback_expectations": tournament.feedback_expectations,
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
    tournament_patch = TournamentPatch(feedback_expectations=form.to_domain())
    await tournament_crud.patch_tournament(session, tournament.id, tournament_patch)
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

    judges = await judge_crud.list_judges(session, tournament.id)
    query = ListFeedbackQuery(tournament.id, round_id=round_.id)
    pieces = await crud.list_feedback(session, query)
    missing = await crud.list_missing_feedback(session, round_.id)
    return templates.TemplateResponse(
        request=request,
        name="round_feedback.html",
        context={
            "tournament": tournament,
            "round": round_,
            "debates": debates,
            "to_enter": FeedbackToEnter.of(missing, debates, judges),
            "given": ShownFeedback.of(pieces, debates, judges),
        },
    )


@feedback_router.get("/debates/{debate_id:int}/feedback")
async def debate_feedback_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    session: SessionDep,
) -> Response:
    context = await _describe_feedback(session, tournament, debate)
    return templates.TemplateResponse(
        request=request,
        name="debate_feedback.html",
        context=context,
    )


async def _describe_feedback(
    session: AsyncSession,
    tournament: Tournament,
    debate: DebateDetails,
) -> dict[str, object]:
    judges = await judge_crud.list_judges(session, tournament.id)
    query = ListFeedbackQuery(tournament.id, debate_id=debate.id)
    pieces = await crud.list_feedback(session, query)
    missing = await crud.list_missing_feedback_in_debate(session, debate.id)
    possible = await crud.list_possible_feedback(session, debate.id)
    panel = [
        (JudgeId(judge.id), f"{judge.name} ({role.value})")
        for role in JudgeRole
        for judge in judges
        if debate.judge_roles.get(JudgeId(judge.id)) == role
    ]
    team_givers = [(FromTeam(team.id), team.name) for team in debate.teams.values()]
    judge_givers = [(FromJudge(judge_id), name) for judge_id, name in panel]
    return {
        "tournament": tournament,
        "details": debate,
        "given": ShownFeedback.of(pieces, [debate], judges),
        "to_enter": FeedbackToEnter.of(missing, [debate], judges),
        "team_choices": _list_choices(team_givers, panel, possible),
        "judge_choices": _list_choices(judge_givers, panel, possible),
        "judge_scores": JUDGE_SCORES,
        "refusals": [],
        "score": "",
        "comments": "",
    }


@feedback_router.post("/debates/{debate_id:int}/feedback")
async def add_feedback(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    form: Annotated[FeedbackForm, Form()],
    session: SessionDep,
) -> Response:
    feedback_create = FeedbackCreate(
        debate_id=debate.id,
        path=form.path.to_domain(),
        score=form.score,
        comments=form.comments,
    )
    try:
        await crud.create_feedback(session, feedback_create)
    except TabbitGiverNotInDebateError, TabbitJudgeNotOnDebateError:
        reason = "One of them is not in this debate now."
    except TabbitFeedbackNotTakenError:
        reason = "This debate does not take it."
    except TabbitFeedbackAlreadyGivenError:
        reason = "It has already been entered."
    else:
        return _go_to_debate_feedback(request, tournament.slug, debate)

    teams = await team_crud.list_teams(session, tournament.id)
    judges = await judge_crud.list_judges(session, tournament.id)
    path = _describe_path(feedback_create.path, teams, judges)
    context = await _describe_feedback(session, tournament, debate)
    return templates.TemplateResponse(
        request=request,
        name="debate_feedback.html",
        context={
            **context,
            "refusals": [f"The feedback from {path} has not been saved. {reason}"],
            "score": form.score,
            "comments": form.comments,
        },
        status_code=http.HTTPStatus.CONFLICT,
    )


@feedback_router.post("/debates/{debate_id:int}/feedback/{feedback_id:int}/delete")
async def remove_feedback(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    feedback_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    piece = await crud.get_feedback(session, feedback_id)
    if piece is None or piece.debate_id != debate.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    await crud.delete_feedback(session, feedback_id)
    return _go_to_debate_feedback(request, tournament.slug, debate)


def _list_choices(
    givers: Sequence[tuple[feedback.Giver, str]],
    panel: Sequence[tuple[JudgeId, str]],
    possible: Collection[Path],
) -> list[PathChoice]:
    """List the feedback that named givers can still give on a panel, by name."""
    return [
        PathChoice(
            path=OfferedPath.from_domain(Path(giver, judge_id)),
            label=f"{giver_name} on {judge_name}",
        )
        for giver, giver_name in givers
        for judge_id, judge_name in panel
        if Path(giver, judge_id) in possible
    ]


def _describe_path(path: Path, teams: Sequence[Team], judges: Sequence[Judge]) -> str:
    team_names = {team.id: team.name for team in teams}
    judge_names = {JudgeId(judge.id): judge.name for judge in judges}
    match path.giver:
        case FromTeam(team_id=team_id):
            giver_name = team_names.get(team_id, "a deleted team")
        case FromJudge(judge_id=giver_id):
            giver_name = judge_names.get(giver_id, "a deleted judge")
        case _:  # pragma: no cover
            assert_never(path.giver)
    return f"{giver_name} on {judge_names.get(path.judge_id, 'a deleted judge')}"


def _go_to_debate_feedback(
    request: Request,
    slug: str,
    debate: DebateDetails,
) -> Response:
    return RedirectResponse(
        request.url_for("debate_feedback_page", slug=slug, debate_id=debate.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
