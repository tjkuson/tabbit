import http
from collections.abc import Collection
from collections.abc import Sequence
from typing import Annotated
from typing import Final
from typing import assert_never

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import result as crud
from tabbit.database.operations.judge import list_judges
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.formats import wsdc
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.rounds import RoundKind
from tabbit.debating.speeches import Speech
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import read_nested_form
from tabbit.http.views.results.ballots import list_judges_with_vote
from tabbit.http.views.results.ballots import name_judge
from tabbit.http.views.results.typed_results import ComparedPart
from tabbit.http.views.results.typed_results import Refusal
from tabbit.http.views.results.typed_results import Refused
from tabbit.http.views.results.typed_results import compare_with_saved
from tabbit.http.views.results.typed_results import decide_by_typed_result
from tabbit.http.views.results.typed_results import describe_typed_result
from tabbit.http.views.results.typed_results import redirect_to_round
from tabbit.http.views.results.wsdc_form import CheckedDecision
from tabbit.http.views.results.wsdc_form import Component
from tabbit.http.views.results.wsdc_form import DraftPanelDecision
from tabbit.http.views.results.wsdc_form import JudgesOfResult
from tabbit.http.views.results.wsdc_form import WalkoverForm
from tabbit.http.views.results.wsdc_form import describe_speech
from tabbit.http.views.results.wsdc_form import ranges_of
from tabbit.http.views.templating import templates


async def _check_format(details: DebateDep) -> None:
    match details.debate:
        case (
            wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            pass
        case _:
            raise HTTPException(http.HTTPStatus.NOT_FOUND)


async def _check_is_not_forfeit(details: DebateDep) -> None:
    if details.is_forfeit:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)


async def _check_sides_are_set(details: DebateDep) -> None:
    if isinstance(details.debate, wsdc.EliminationDebateBeforeToss):
        raise HTTPException(http.HTTPStatus.CONFLICT)


async def _list_judges(details: DebateDep, session: SessionDep) -> JudgesOfResult:
    judges = await list_judges(session, details.round.tournament_id)
    with_vote = list_judges_with_vote(judges, details)
    match details.result:
        case wsdc.PanelDecision(absent=absent):
            absent_and_gone = [
                judge
                for judge in judges
                if judge.id in absent and judge not in with_vote
            ]
        case _:
            absent_and_gone = []
    return JudgesOfResult(
        with_vote=with_vote,
        absent_and_gone=absent_and_gone,
        names={judge.id: judge.name for judge in judges},
    )


type JudgesDep = Annotated[JudgesOfResult, Depends(_list_judges)]


async def _read_draft(request: Request) -> DraftPanelDecision:
    return await read_nested_form(request, DraftPanelDecision)


type DraftDep = Annotated[DraftPanelDecision, Depends(_read_draft)]


wsdc_results_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/wsdc-result",
    dependencies=[Depends(_check_format)],
)


@wsdc_results_router.get("", dependencies=[Depends(_check_is_not_forfeit)])
async def wsdc_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judges: JudgesDep,
) -> Response:
    draft = DraftPanelDecision.from_debate(debate)
    return templates.TemplateResponse(
        request=request,
        name="wsdc_result.html",
        context=_page_context(
            tournament,
            debate,
            judges,
            draft,
            draft.check(debate, judges),
            is_typed=False,
            absent=_list_absent_teams(debate),
            refusal=None,
            comparison=[],
        ),
    )


@wsdc_results_router.api_route(
    "/totals",
    methods=["QUERY"],
    dependencies=[Depends(_check_sides_are_set)],
)
async def wsdc_result_totals(
    request: Request,
    debate: DebateDep,
    judges: JudgesDep,
    draft: DraftDep,
) -> Response:
    """Show what each ballot adds up to and who would win, without saving it."""
    checked = draft.check(debate, judges)
    return templates.TemplateResponse(
        request=request,
        name="wsdc_totals.html",
        context={
            **_totals_context(debate, judges, checked),
            "reasons": checked.explain(),
        },
    )


@wsdc_results_router.post("", dependencies=[Depends(_check_sides_are_set)])
async def save_panel_decision(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judges: JudgesDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    checked = draft.check(debate, judges)
    decided = await decide_by_typed_result(
        session,
        debate,
        checked.outcome,
        revision=draft.revision,
        has_moved=not draft.has_same_sides_as(debate),
        judge_changes=draft.list_judge_changes(debate, judges),
    )
    if isinstance(decided, Refusal):
        return templates.TemplateResponse(
            request=request,
            name="wsdc_result.html",
            context=_page_context(
                tournament,
                debate,
                judges,
                draft,
                checked,
                is_typed=True,
                absent=_list_absent_teams(debate),
                refusal=decided,
                comparison=compare_with_saved(
                    debate,
                    checked.outcome,
                    _compare_ballots(debate, judges, draft, checked),
                    revision=draft.revision,
                ),
            ),
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)


@wsdc_results_router.post("/walkover")
async def save_walkover(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judges: JudgesDep,
    form: Annotated[WalkoverForm, Form()],
    session: SessionDep,
) -> Response:
    if len(form.absent) == 0:
        typed = Refused(["A walkover needs a team that was absent."])
    else:
        typed = wsdc.Walkover(frozenset(form.absent))
    try:
        decided = await decide_by_typed_result(
            session,
            debate,
            typed,
            revision=form.revision,
        )
    except (TabbitTeamNotInDebateError, wsdc.TabbitNoWinnerError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    if isinstance(decided, Refusal):
        draft = DraftPanelDecision.from_debate(debate)
        return templates.TemplateResponse(
            request=request,
            name="wsdc_result.html",
            context=_page_context(
                tournament,
                debate,
                judges,
                draft,
                draft.check(debate, judges),
                is_typed=False,
                absent=form.absent,
                refusal=decided,
                comparison=compare_with_saved(
                    debate,
                    typed,
                    revision=form.revision,
                ),
            ),
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)


def _compare_ballots(
    debate: DebateDetails,
    judges: JudgesOfResult,
    typed_draft: DraftPanelDecision,
    typed: CheckedDecision,
) -> list[ComparedPart]:
    """Compare who spoke and each judge's ballot, if the saved result has ballots.

    The smaller parts are left out if they are the same.
    """
    if not isinstance(debate.result, wsdc.PanelDecision):
        return []

    saved_draft = DraftPanelDecision.from_debate(debate)
    saved = saved_draft.check(debate, judges)
    speakers = [
        ComparedPart(
            label=f"{team.name}'s speakers",
            saved=_describe_speakers(saved.speakers[team.id], team),
            typed=_describe_speakers(typed.speakers[team.id], team),
        )
        for team in debate.teams.values()
    ]
    ballots = [
        ComparedPart(
            label=judge.name,
            saved=_describe_ballot(saved, judge, debate),
            typed=_describe_ballot(typed, judge, debate),
        )
        for judge in judges.with_vote
    ]
    speeches = [
        ComparedPart(
            label=f"{judge.name}, {team.name}, {speech.label}",
            saved=describe_speech(saved.ballots[judge.id].speeches[team.id][speech]),
            typed=describe_speech(typed.ballots[judge.id].speeches[team.id][speech]),
        )
        for judge in judges.with_vote
        if judge.id in saved.ballots and judge.id in typed.ballots
        for team in debate.teams.values()
        for speech in Speech
    ]
    absences = [
        ComparedPart(
            label=judge.name,
            saved="absent",
            typed="absent" if typed_draft.ballot_of(judge).is_absent else "not absent",
        )
        for judge in judges.absent_and_gone
    ]
    senior_judge = ComparedPart(
        label="Senior judge",
        saved=name_judge(saved_draft.senior_judge_id, judges.with_vote),
        typed=name_judge(typed_draft.senior_judge_id, judges.with_vote),
    )
    smaller = [*speeches, *absences, senior_judge]
    return [*speakers, *ballots, *(part for part in smaller if part.is_different)]


def _describe_speakers(speakers: wsdc.TeamSpeakers | Refused, team: TeamDetails) -> str:
    names = {speaker.id: speaker.name for speaker in team.speakers}
    match speakers:
        case wsdc.TeamSpeakers(announced=announced, substantive=substantive):
            main_speeches = [
                names[speaker_id]
                if speaker_id == announced_id
                else f"{names[speaker_id]} (for {names[announced_id]})"
                for announced_id, speaker_id in zip(announced, substantive, strict=True)
            ]
            return f"{', '.join(main_speeches)}, reply by {names[speakers.reply]}"
        case Refused():
            return "not all chosen"
        case _:  # pragma: no cover
            assert_never(speakers)


def _describe_ballot(
    checked: CheckedDecision,
    judge: Judge,
    debate: DebateDetails,
) -> str:
    if judge.id in checked.ballots:
        return checked.ballots[judge.id].describe(debate)
    else:
        return "absent"


def _list_absent_teams(debate: DebateDetails) -> Collection[int]:
    match debate.result:
        case wsdc.Walkover(absent=absent):
            return absent
        case _:
            return []


def _totals_context(
    debate: DebateDetails,
    judges: JudgesOfResult,
    checked: CheckedDecision,
) -> dict[str, object]:
    return {
        "debate": debate,
        "judges": judges.with_vote,
        "speeches": Speech,
        "checked": checked,
        "outcomes": describe_typed_result(debate, checked.outcome),
    }


def _page_context(
    tournament: Tournament,
    debate: DebateDetails,
    judges: JudgesOfResult,
    draft: DraftPanelDecision,
    checked: CheckedDecision,
    *,
    is_typed: bool,
    absent: Collection[int],
    refusal: Refusal | None,
    comparison: Sequence[ComparedPart],
) -> dict[str, object]:
    return {
        **_totals_context(debate, judges, checked),
        "tournament": tournament,
        "absent_and_gone": judges.absent_and_gone,
        "draft": draft,
        "is_typed": is_typed,
        "absent": absent,
        "saved_absent": _list_absent_teams(debate),
        "refusal": refusal,
        "comparison": comparison,
        "is_elimination": debate.round.kind == RoundKind.ELIMINATION,
        "is_before_toss": isinstance(debate.debate, wsdc.EliminationDebateBeforeToss),
        "components": Component,
        "mark_ranges": {speech: ranges_of(speech) for speech in Speech},
    }
