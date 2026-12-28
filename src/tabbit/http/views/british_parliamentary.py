import http
from typing import Annotated
from typing import Final
from typing import Self
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from pydantic import BaseModel
from pydantic import ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import result as crud
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import EliminationDebate
from tabbit.debating.british_parliamentary import EliminationResult
from tabbit.debating.british_parliamentary import Position
from tabbit.debating.british_parliamentary import PreliminaryDebate
from tabbit.debating.british_parliamentary import PreliminaryResult
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.results import Undecided
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import read_nested_form
from tabbit.http.views.results import ComparedPart
from tabbit.http.views.results import Refusal
from tabbit.http.views.results import Refused
from tabbit.http.views.results import check_typed_result
from tabbit.http.views.results import compare_with_saved
from tabbit.http.views.results import describe_typed_result
from tabbit.http.views.results import redirect_to_round
from tabbit.http.views.templating import templates


async def _check_is_preliminary(details: DebateDep) -> None:
    if not isinstance(details.debate, PreliminaryDebate):
        raise HTTPException(http.HTTPStatus.NOT_FOUND)


preliminary_results_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/british-parliamentary-preliminary-result",
    dependencies=[Depends(_check_is_preliminary)],
)


async def _get_elimination_debate(details: DebateDep) -> EliminationDebate:
    debate = details.debate
    match debate:
        case EliminationDebate():
            return debate
        case _:
            raise HTTPException(http.HTTPStatus.NOT_FOUND)


type EliminationDebateDep = Annotated[
    EliminationDebate,
    Depends(_get_elimination_debate),
]

elimination_results_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/british-parliamentary-elimination-result",
)


@final
class DraftSpeech(BaseModel):
    """What was typed for a speech, with a blank for anything that is left out."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    speaker_id: str = ""
    points: str = ""

    @classmethod
    def from_domain(cls, speech: Speech) -> Self:
        return cls(speaker_id=str(speech.speaker_id), points=str(speech.points))

    def check(self, team: TeamDetails) -> Speech | Refused:
        allowed = Speech.allowed_points
        faults = []
        if self.speaker_id not in {str(speaker.id) for speaker in team.speakers}:
            faults.append("no speaker")
        if self.points == "":
            faults.append("no points")
        elif self.points not in {str(points) for points in allowed}:
            faults.append(
                f'points are "{self.points}", not a whole number from {min(allowed)} '
                f"to {max(allowed)}",
            )
        if len(faults) > 0:
            return Refused(faults)
        return Speech(speaker_id=int(self.speaker_id), points=int(self.points))


@final
class DraftSpeeches(BaseModel):
    """What was typed for a team."""

    model_config = ConfigDict(extra="forbid")

    first: DraftSpeech = DraftSpeech()
    second: DraftSpeech = DraftSpeech()

    def in_order(self) -> tuple[DraftSpeech, DraftSpeech]:
        return self.first, self.second


@final
class DraftResult(BaseModel):
    """What the fields of the result page hold.

    The names say whose they are, such as `speeches.3.first.points` for team 3.
    `positions` has the team that the page showed in each position.
    """

    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64
    positions: dict[Position, PositiveInt64]
    speeches: dict[PositiveInt64, DraftSpeeches] = {}

    @classmethod
    def from_debate(cls, debate: DebateDetails) -> Self:
        """Start a correction of the debate's result, or its first result."""
        positions = {position: debate.teams[position].id for position in Position}
        match debate.result:
            case PreliminaryResult(speeches=saved):
                speeches = {
                    positions[position]: DraftSpeeches(
                        first=DraftSpeech.from_domain(first),
                        second=DraftSpeech.from_domain(second),
                    )
                    for position, (first, second) in saved.items()
                }
            case _:
                speeches = {}
        return cls(revision=debate.revision, positions=positions, speeches=speeches)

    def speeches_of(self, team: TeamDetails) -> tuple[DraftSpeech, DraftSpeech]:
        return self.speeches.get(team.id, DraftSpeeches()).in_order()

    def has_same_positions_as(self, debate: DebateDetails) -> bool:
        return self.positions == {
            position: debate.teams[position].id for position in Position
        }

    def check(self, debate: DebateDetails) -> PreliminaryResult | Refused:
        """Work out the result, or what has to be put right before there is one."""
        speeches = {}
        reasons = []
        for position in Position:
            team = debate.teams[position]
            checked = [speech.check(team) for speech in self.speeches_of(team)]
            match checked:
                case [Speech() as first, Speech() as second]:
                    speeches[position] = (first, second)
                case _:
                    reasons.extend(
                        f"{team.name}, {speaker} speaker: {', '.join(speech.reasons)}."
                        for speaker, speech in zip(
                            ["first", "second"],
                            checked,
                            strict=True,
                        )
                        if isinstance(speech, Refused)
                    )
        if len(reasons) > 0:
            return Refused(reasons)

        try:
            return PreliminaryResult(speeches=frozendict(speeches))
        except TabbitTiedTeamsError as exc:
            return Refused(
                [
                    f"{' and '.join(debate.teams[position].name for position in tied)} "
                    "have the same total points."
                    for tied in exc.ties
                ],
            )


async def _read_draft(request: Request) -> DraftResult:
    return await read_nested_form(request, DraftResult)


type DraftDep = Annotated[DraftResult, Depends(_read_draft)]


@final
class EliminationResultForm(BaseModel):
    """The ticked boxes of the teams that advance. Browsers do not send the others."""

    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64
    advancing: list[Position] = []


@preliminary_results_router.get("")
async def british_parliamentary_preliminary_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
) -> Response:
    draft = DraftResult.from_debate(debate)
    return templates.TemplateResponse(
        request=request,
        name="british_parliamentary_preliminary_result.html",
        context={
            **_ranking_context(tournament, debate, draft.check(debate), refusal=None),
            "draft": draft,
            "comparison": [],
        },
    )


@preliminary_results_router.api_route("/ranking", methods=["QUERY"])
async def british_parliamentary_preliminary_result_ranking(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    """Show how a result would rank the teams, without saving it."""
    checked = draft.check(debate)
    result = await _check_with_debate(session, debate, draft, checked)
    refusal = result if isinstance(result, Refusal) else None
    return templates.TemplateResponse(
        request=request,
        name="british_parliamentary_totals.html",
        context=_ranking_context(tournament, debate, checked, refusal),
    )


@preliminary_results_router.post("")
async def save_british_parliamentary_preliminary_result(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    """Save a debate's result, unless another has been saved since the page opened."""
    checked = draft.check(debate)
    result = await _check_with_debate(session, debate, draft, checked)
    match result:
        case PreliminaryResult():
            await crud.save_result(session, debate, result, revision=draft.revision)
            return redirect_to_round(request, tournament, debate)
        case Refusal():
            return templates.TemplateResponse(
                request=request,
                name="british_parliamentary_preliminary_result.html",
                context={
                    **_ranking_context(tournament, debate, checked, refusal=result),
                    "draft": draft,
                    "comparison": compare_with_saved(
                        debate,
                        checked,
                        _compare_speeches(debate, draft),
                        revision=draft.revision,
                    ),
                },
                status_code=result.status,
            )
        case _:  # pragma: no cover
            assert_never(result)


async def _check_with_debate(
    session: AsyncSession,
    debate: DebateDetails,
    draft: DraftResult,
    checked: PreliminaryResult | Refused,
) -> PreliminaryResult | Refusal:
    return await check_typed_result(
        session,
        debate,
        checked,
        revision=draft.revision,
        has_moved=not draft.has_same_positions_as(debate),
    )


def _compare_speeches(debate: DebateDetails, typed: DraftResult) -> list[ComparedPart]:
    saved = DraftResult.from_debate(debate)
    return [
        ComparedPart(
            label=f"{team.name}'s speeches",
            saved=_describe_speeches(saved, team),
            typed=_describe_speeches(typed, team),
        )
        for team in debate.teams.values()
    ]


def _describe_speeches(draft: DraftResult, team: TeamDetails) -> str:
    names = {str(speaker.id): speaker.name for speaker in team.speakers}
    return ", ".join(
        f"{names.get(speech.speaker_id, 'nobody')} {speech.points}"
        for speech in draft.speeches_of(team)
    )


def _ranking_context(
    tournament: Tournament,
    debate: DebateDetails,
    checked: PreliminaryResult | Refused,
    refusal: Refusal | None,
) -> dict[str, object]:
    return {
        "tournament": tournament,
        "debate": debate,
        "checked": checked,
        "ranking": describe_typed_result(debate, checked),
        "allowed_points": Speech.allowed_points,
        "refusal": refusal,
    }


@elimination_results_router.get("")
async def british_parliamentary_elimination_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    drawn: EliminationDebateDep,
) -> Response:
    if drawn.outcome is Undecided:
        advancing = frozenset()
    else:
        advancing = drawn.outcome.advancing
    return templates.TemplateResponse(
        request=request,
        name="british_parliamentary_elimination_result.html",
        context={
            "tournament": tournament,
            "debate": debate,
            "advancing_count": drawn.advancing_count,
            "advancing": advancing,
            "refusal": None,
            "comparison": [],
        },
    )


@elimination_results_router.post("")
async def save_british_parliamentary_elimination_result(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    drawn: EliminationDebateDep,
    form: Annotated[EliminationResultForm, Form()],
    session: SessionDep,
) -> Response:
    if len(form.advancing) == drawn.advancing_count:
        typed = EliminationResult(frozenset(form.advancing))
    else:
        typed = Refused(
            [f"The number of teams ticked has to be {drawn.advancing_count}."],
        )
    result = await check_typed_result(session, debate, typed, revision=form.revision)
    match result:
        case EliminationResult():
            await crud.save_result(session, debate, result, revision=form.revision)
            return redirect_to_round(request, tournament, debate)
        case Refusal():
            return templates.TemplateResponse(
                request=request,
                name="british_parliamentary_elimination_result.html",
                context={
                    "tournament": tournament,
                    "debate": debate,
                    "advancing_count": drawn.advancing_count,
                    "advancing": form.advancing,
                    "refusal": result,
                    "comparison": compare_with_saved(
                        debate,
                        typed,
                        revision=form.revision,
                    ),
                },
                status_code=result.status,
            )
        case _:  # pragma: no cover
            assert_never(result)
