import enum
import http
from typing import Annotated
from typing import Final
from typing import Literal
from typing import Self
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
from tabbit.debating.formats import Debate
from tabbit.debating.formats.british_parliamentary import EliminationDebate
from tabbit.debating.formats.british_parliamentary import EliminationResult
from tabbit.debating.formats.british_parliamentary import Position
from tabbit.debating.formats.british_parliamentary import PreliminaryDebate
from tabbit.debating.formats.british_parliamentary import PreliminaryResult
from tabbit.debating.formats.british_parliamentary import Speech
from tabbit.debating.formats.british_parliamentary import TabbitRankingNotInPointsError
from tabbit.debating.formats.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.positions import ByPosition
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import read_nested_form
from tabbit.http.views.results.typed_results import ComparedPart
from tabbit.http.views.results.typed_results import Refusal
from tabbit.http.views.results.typed_results import Refused
from tabbit.http.views.results.typed_results import compare_with_saved
from tabbit.http.views.results.typed_results import decide_by_typed_result
from tabbit.http.views.results.typed_results import describe_typed_result
from tabbit.http.views.results.typed_results import redirect_to_round
from tabbit.http.views.templating import templates


async def _check_is_preliminary(details: DebateDep) -> None:
    if not isinstance(details.debate, PreliminaryDebate):
        raise HTTPException(http.HTTPStatus.NOT_FOUND)


british_parliamentary_preliminary_router: Final = APIRouter(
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

british_parliamentary_elimination_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/british-parliamentary-elimination-result",
)


@final
class Place(enum.Enum):
    """Where the judges rank a team in a debate."""

    FIRST = "1"
    SECOND = "2"
    THIRD = "3"
    FOURTH = "4"

    @property
    def label(self) -> str:
        return self.name.lower()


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
    `positions` has the team that the page showed in each position, and `places` has
    where the judges have ranked each team.
    """

    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64
    positions: dict[Position, PositiveInt64]
    places: dict[PositiveInt64, Place | Literal[""]] = {}
    speeches: dict[PositiveInt64, DraftSpeeches] = {}

    @classmethod
    def from_debate(cls, debate: DebateDetails) -> Self:
        """Start a correction of the debate's result, or its first result."""
        positions = {position: debate.teams[position].id for position in Position}
        match debate.result:
            case PreliminaryResult(speeches=saved, ranking=ranking):
                return cls(
                    revision=debate.revision,
                    positions=positions,
                    places={
                        positions[position]: place
                        for place, position in zip(Place, ranking, strict=True)
                    },
                    speeches={
                        positions[position]: DraftSpeeches(
                            first=DraftSpeech.from_domain(first),
                            second=DraftSpeech.from_domain(second),
                        )
                        for position, (first, second) in saved.values.items()
                    },
                )
            case _:
                return cls(revision=debate.revision, positions=positions)

    def place_of(self, team: TeamDetails) -> Place | Literal[""]:
        return self.places.get(team.id, "")

    def speeches_of(self, team: TeamDetails) -> tuple[DraftSpeech, DraftSpeech]:
        return self.speeches.get(team.id, DraftSpeeches()).in_order()

    def has_same_positions_as(self, debate: DebateDetails) -> bool:
        return self.positions == {
            position: debate.teams[position].id for position in Position
        }

    def check(self, debate: DebateDetails) -> PreliminaryResult | Refused:
        """Work out the result, or what has to be put right before there is one."""
        by_place = {}
        speeches = {}
        reasons = []
        for position in Position:
            team = debate.teams[position]
            place = self.place_of(team)
            if place == "":
                reasons.append(f"{team.name} has no place.")
            elif place in by_place:
                other = debate.teams[by_place[place]].name
                reasons.append(f"{other} and {team.name} have the same place.")
            else:
                by_place[place] = position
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
            return PreliminaryResult.handed_in(
                ranking=[by_place[place] for place in Place],
                speeches=ByPosition(Position, frozendict(speeches)),
            )
        except TabbitTiedTeamsError as exc:
            return Refused(
                [
                    f"{' and '.join(debate.teams[position].name for position in tied)} "
                    "have the same total points."
                    for tied in exc.ties
                ],
            )
        except TabbitRankingNotInPointsError as exc:
            typed = {position: place for place, position in by_place.items()}
            return Refused(
                [
                    f"{debate.teams[position].name} is {typed[position].label} on the "
                    f"ballot, but {place.label} by its points."
                    for place, position in zip(Place, exc.by_points, strict=True)
                    if typed[position] != place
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


@british_parliamentary_preliminary_router.get("")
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


@british_parliamentary_preliminary_router.api_route("/ranking", methods=["QUERY"])
async def british_parliamentary_preliminary_result_ranking(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    """Show how a result would rank the teams, without saving it."""
    checked = draft.check(debate)
    decided = await _decide(session, debate, draft, checked)
    refusal = decided if isinstance(decided, Refusal) else None
    return templates.TemplateResponse(
        request=request,
        name="british_parliamentary_totals.html",
        context=_ranking_context(tournament, debate, checked, refusal),
    )


@british_parliamentary_preliminary_router.post("")
async def save_british_parliamentary_preliminary_result(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    draft: DraftDep,
    session: SessionDep,
) -> Response:
    """Save a debate's result, unless another has been saved since the page opened."""
    checked = draft.check(debate)
    decided = await _decide(session, debate, draft, checked)
    if isinstance(decided, Refusal):
        return templates.TemplateResponse(
            request=request,
            name="british_parliamentary_preliminary_result.html",
            context={
                **_ranking_context(tournament, debate, checked, refusal=decided),
                "draft": draft,
                "comparison": compare_with_saved(
                    debate,
                    checked,
                    _compare_speeches(debate, draft),
                    revision=draft.revision,
                ),
            },
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)


async def _decide(
    session: AsyncSession,
    debate: DebateDetails,
    draft: DraftResult,
    checked: PreliminaryResult | Refused,
) -> Debate | Refusal:
    return await decide_by_typed_result(
        session,
        debate,
        checked,
        revision=draft.revision,
        has_moved=not draft.has_same_positions_as(debate),
    )


def _compare_speeches(debate: DebateDetails, typed: DraftResult) -> list[ComparedPart]:
    """Compare who spoke and their points, if the saved result has any."""
    if not isinstance(debate.result, PreliminaryResult):
        return []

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
        "places": Place,
        "allowed_points": Speech.allowed_points,
        "refusal": refusal,
    }


@british_parliamentary_elimination_router.get("")
async def british_parliamentary_elimination_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    drawn: EliminationDebateDep,
) -> Response:
    if isinstance(drawn.outcome, EliminationResult):
        advancing = drawn.outcome.advancing
    else:
        advancing = frozenset()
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


@british_parliamentary_elimination_router.post("")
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
    decided = await decide_by_typed_result(
        session,
        debate,
        typed,
        revision=form.revision,
    )
    if isinstance(decided, Refusal):
        return templates.TemplateResponse(
            request=request,
            name="british_parliamentary_elimination_result.html",
            context={
                "tournament": tournament,
                "debate": debate,
                "advancing_count": drawn.advancing_count,
                "advancing": form.advancing,
                "refusal": decided,
                "comparison": compare_with_saved(
                    debate,
                    typed,
                    revision=form.revision,
                ),
            },
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)
