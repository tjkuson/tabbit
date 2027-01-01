import http
from typing import Annotated
from typing import Final
from typing import assert_never

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import result as crud
from tabbit.database.operations.judge import list_judges
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.session import SessionDep
from tabbit.debating.formats.australs import BallotSet
from tabbit.debating.formats.australs import EliminationDebate
from tabbit.debating.formats.australs import EliminationDebateBeforeToss
from tabbit.debating.formats.australs import IronPersonPermission
from tabbit.debating.formats.australs import NotIronPerson
from tabbit.debating.formats.australs import PreliminaryDebate
from tabbit.debating.speeches import Speech
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import read_nested_form
from tabbit.http.views.results.australs_form import CheckedDecision
from tabbit.http.views.results.australs_form import DraftDecision
from tabbit.http.views.results.australs_form import DrawnDebate
from tabbit.http.views.results.australs_form import JudgesOfResult
from tabbit.http.views.results.ballots import keep_speakers
from tabbit.http.views.results.ballots import list_judges_with_vote
from tabbit.http.views.results.typed_results import ComparedPart
from tabbit.http.views.results.typed_results import Refusal
from tabbit.http.views.results.typed_results import compare_with_saved
from tabbit.http.views.results.typed_results import decide_by_typed_result
from tabbit.http.views.results.typed_results import describe_typed_result
from tabbit.http.views.results.typed_results import redirect_to_round
from tabbit.http.views.templating import templates


async def _get_drawn_debate(details: DebateDep) -> DrawnDebate:
    debate = details.debate
    match debate:
        case PreliminaryDebate() | EliminationDebate():
            return debate
        case EliminationDebateBeforeToss():
            raise HTTPException(http.HTTPStatus.CONFLICT)
        case _:
            raise HTTPException(http.HTTPStatus.NOT_FOUND)


type DrawnDebateDep = Annotated[DrawnDebate, Depends(_get_drawn_debate)]


async def _list_judges(details: DebateDep, session: SessionDep) -> JudgesOfResult:
    judges = await list_judges(session, details.round.tournament_id)
    return JudgesOfResult(
        with_vote=list_judges_with_vote(judges, details),
        names={judge.id: judge.name for judge in judges},
    )


type JudgesDep = Annotated[JudgesOfResult, Depends(_list_judges)]


async def _read_draft(request: Request) -> DraftDecision:
    return await read_nested_form(request, DraftDecision)


type DraftDep = Annotated[DraftDecision, Depends(_read_draft)]


australs_results_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/australs-result",
)


@australs_results_router.get("")
async def australs_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    drawn: DrawnDebateDep,
    judges: JudgesDep,
) -> Response:
    draft = DraftDecision.from_debate(debate)
    return templates.TemplateResponse(
        request=request,
        name="australs_result.html",
        context={
            **_totals_context(debate, judges, draft.check(debate, drawn, judges)),
            "tournament": tournament,
            "marking": drawn.marking,
            "speeches": Speech,
            "draft": draft,
            "refusal": None,
            "comparison": [],
        },
    )


@australs_results_router.api_route("/totals", methods=["QUERY"])
async def australs_result_totals(
    request: Request,
    debate: DebateDep,
    drawn: DrawnDebateDep,
    judges: JudgesDep,
    draft: DraftDep,
) -> Response:
    """Show what each ballot adds up to and who would win, without saving it."""
    checked = draft.check(debate, drawn, judges)
    return templates.TemplateResponse(
        request=request,
        name="australs_totals.html",
        context={
            **_totals_context(debate, judges, checked),
            "reasons": checked.explain(),
        },
    )


@australs_results_router.post("")
async def save_australs_result(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    drawn: DrawnDebateDep,
    judges: JudgesDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    checked = draft.check(debate, drawn, judges)
    decided = await decide_by_typed_result(
        session,
        debate,
        checked.outcome,
        revision=draft.revision,
        has_moved=not draft.has_same_sides_as(debate),
        judge_changes=draft.list_judge_changes(debate, judges, drawn.marking),
    )
    if isinstance(decided, Refusal):
        return templates.TemplateResponse(
            request=request,
            name="australs_result.html",
            context={
                **_totals_context(debate, judges, checked),
                "tournament": tournament,
                "marking": drawn.marking,
                "speeches": Speech,
                "draft": draft,
                "refusal": decided,
                "comparison": compare_with_saved(
                    debate,
                    checked.outcome,
                    _compare_ballots(debate, judges, draft),
                    revision=draft.revision,
                ),
            },
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)


def _totals_context(
    debate: DebateDetails,
    judges: JudgesOfResult,
    checked: CheckedDecision,
) -> dict[str, object]:
    return {
        "debate": debate,
        "judges": judges.with_vote,
        "checked": checked,
        "outcomes": describe_typed_result(debate, checked.outcome),
    }


def _compare_ballots(
    debate: DebateDetails,
    judges: JudgesOfResult,
    typed: DraftDecision,
) -> list[ComparedPart]:
    """Compare who spoke and the marks, if the saved result has any."""
    if not isinstance(debate.result, BallotSet):
        return []

    saved = DraftDecision.from_debate(debate)
    speakers = [
        ComparedPart(
            label=f"{team.name}'s speakers",
            saved=_name_speakers(saved, team),
            typed=_name_speakers(typed, team),
        )
        for team in debate.teams.values()
    ]
    marks = [
        ComparedPart(
            label=f"{judge.name}, {team.name}",
            saved=", ".join(saved.ballot_of(judge).marks_of(team).values()),
            typed=", ".join(typed.ballot_of(judge).marks_of(team).values()),
        )
        for judge in judges.with_vote
        for team in debate.teams.values()
    ]
    return [*speakers, *marks]


def _name_speakers(draft: DraftDecision, team: TeamDetails) -> str:
    names = {speaker.id: speaker.name for speaker in team.speakers}
    gave = keep_speakers(draft.speakers_of(team), team)
    in_order = [
        names[gave[speech]] if speech in gave else "nobody" for speech in Speech
    ]
    permission = draft.iron_person_of(team)
    if permission is NotIronPerson:
        return ", ".join(in_order)
    else:
        return f"{', '.join(in_order)} ({_describe_permission(permission)})"


def _describe_permission(permission: IronPersonPermission) -> str:
    match permission:
        case IronPersonPermission.GIVEN:
            return "iron-person with permission"
        case IronPersonPermission.NOT_GIVEN:
            return "iron-person without permission"
        case _:  # pragma: no cover
            assert_never(permission)
