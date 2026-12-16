import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import replace
from typing import Annotated
from typing import Final
from typing import Self
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.operations import ballot as crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import Speech
from tabbit.debating.british_parliamentary import TabbitTiedTeamsError
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.exceptions import TabbitBallotChangedError
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

ballots_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/ballot",
)


async def _get_debate(
    tournament: TournamentDep,
    debate_id: PositiveInt64,
    session: SessionDep,
) -> DebateDetails:
    debate = await debate_crud.get_debate_details(session, debate_id)
    if debate is None or debate.round.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return debate


type DebateDep = Annotated[DebateDetails, Depends(_get_debate)]


@final
@dataclass(frozen=True, slots=True)
class IncompleteBallot:
    """A ballot with a speaker or points left out."""


@final
@dataclass(frozen=True, slots=True)
class DisallowedPoints:
    """Points that were typed for a team's first or second speech."""

    position: DebatePosition
    sequence: int
    points: str


@final
@dataclass(frozen=True, slots=True)
class DisallowedBallot:
    """A ballot with points that no speech can have."""

    disallowed: Sequence[DisallowedPoints]


@final
@dataclass(frozen=True, slots=True)
class TiedBallot:
    """A ballot that puts teams level with each other."""

    ties: Sequence[Sequence[DebatePosition]]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DraftSpeech:
    """What was typed for a speech, with a blank for anything that is left out."""

    speaker_id: str
    points: str

    @classmethod
    def from_domain(cls, speech: Speech) -> Self:
        return cls(speaker_id=str(speech.speaker_id), points=str(speech.points))


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class DraftBallot:
    """A ballot as it is typed, with each team's speeches in speaking order."""

    revision: int
    speeches: Mapping[DebatePosition, tuple[DraftSpeech, DraftSpeech]]

    @classmethod
    def from_details(cls, details: DebateDetails) -> Self:
        """Start a correction of the debate's ballot, or its first ballot."""
        debate = details.debate
        match debate:
            case DecidedDebate(ballot=ballot):
                speeches = {
                    position: (
                        DraftSpeech.from_domain(first),
                        DraftSpeech.from_domain(second),
                    )
                    for position, (first, second) in ballot.speeches.items()
                }
            case UndecidedDebate():
                blank = DraftSpeech(speaker_id="", points="")
                speeches = dict.fromkeys(DebatePosition, (blank, blank))
            case _:  # pragma: no cover
                assert_never(debate)
        return cls(revision=details.ballot_revision, speeches=speeches)

    def check(
        self,
        teams: Mapping[DebatePosition, TeamDetails],
    ) -> Ballot | TiedBallot | DisallowedBallot | IncompleteBallot:
        """Work out the ballot, or what has to be put right before there is one."""
        allowed_points = {str(points) for points in Speech.allowed_points}
        disallowed = [
            DisallowedPoints(position=position, sequence=sequence, points=speech.points)
            for position, pair in self.speeches.items()
            for sequence, speech in enumerate(pair, start=1)
            if speech.points != "" and speech.points not in allowed_points
        ]
        if len(disallowed) > 0:
            return DisallowedBallot(disallowed)

        speeches = {}
        for position, pair in self.speeches.items():
            speaker_ids = {str(speaker.id) for speaker in teams[position].speakers}
            if any(
                speech.points == "" or speech.speaker_id not in speaker_ids
                for speech in pair
            ):
                return IncompleteBallot()

            first, second = (
                Speech(speaker_id=int(speech.speaker_id), points=int(speech.points))
                for speech in pair
            )
            speeches[position] = (first, second)
        try:
            return Ballot(speeches=frozendict(speeches))
        except TabbitTiedTeamsError as exc:
            return TiedBallot(exc.ties)


@final
class BallotForm(BaseModel):
    """The fields of the ballot page, where each pair is in speaking order."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: NonNegativeInt64
    opening_government_speakers: tuple[str, str] = ("", "")
    opening_government_points: tuple[str, str] = ("", "")
    opening_opposition_speakers: tuple[str, str] = ("", "")
    opening_opposition_points: tuple[str, str] = ("", "")
    closing_government_speakers: tuple[str, str] = ("", "")
    closing_government_points: tuple[str, str] = ("", "")
    closing_opposition_speakers: tuple[str, str] = ("", "")
    closing_opposition_points: tuple[str, str] = ("", "")

    def to_draft(self) -> DraftBallot:
        return DraftBallot(
            revision=self.revision,
            speeches={
                DebatePosition.OPENING_GOVERNMENT: _pair_speeches(
                    speakers=self.opening_government_speakers,
                    points=self.opening_government_points,
                ),
                DebatePosition.OPENING_OPPOSITION: _pair_speeches(
                    speakers=self.opening_opposition_speakers,
                    points=self.opening_opposition_points,
                ),
                DebatePosition.CLOSING_GOVERNMENT: _pair_speeches(
                    speakers=self.closing_government_speakers,
                    points=self.closing_government_points,
                ),
                DebatePosition.CLOSING_OPPOSITION: _pair_speeches(
                    speakers=self.closing_opposition_speakers,
                    points=self.closing_opposition_points,
                ),
            },
        )


def _pair_speeches(
    *,
    speakers: tuple[str, str],
    points: tuple[str, str],
) -> tuple[DraftSpeech, DraftSpeech]:
    return (
        DraftSpeech(speaker_id=speakers[0], points=points[0]),
        DraftSpeech(speaker_id=speakers[1], points=points[1]),
    )


@ballots_router.get("")
async def ballot_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
) -> Response:
    """Show the form for a debate's ballot, filled in if it has already been saved."""
    return templates.TemplateResponse(
        request=request,
        name="ballot.html",
        context=_form_context(tournament, debate, DraftBallot.from_details(debate)),
    )


@ballots_router.get("/ranking")
async def ballot_ranking(
    request: Request,
    debate: DebateDep,
    form: Annotated[BallotForm, Query()],
) -> Response:
    """Show how a ballot would rank the teams, without saving it."""
    return templates.TemplateResponse(
        request=request,
        name="ranking.html",
        context={
            "debate": debate,
            "checked": form.to_draft().check(debate.teams),
            "allowed_points": Speech.allowed_points,
        },
    )


@ballots_router.post("")
async def save_ballot(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    form: Annotated[BallotForm, Form()],
    session: SessionDep,
) -> Response:
    """Save a debate's ballot, unless another has been saved since the page opened.

    Sending the same ballot twice saves it once.
    """
    draft = form.to_draft()
    ballot = draft.check(debate.teams)
    if not isinstance(ballot, Ballot):
        return templates.TemplateResponse(
            request=request,
            name="ballot_refused.html",
            context=_form_context(tournament, debate, draft),
            status_code=http.HTTPStatus.UNPROCESSABLE_CONTENT,
        )

    try:
        await crud.save_ballot(session, debate, ballot, revision=draft.revision)
    except TabbitBallotChangedError:
        correction = replace(draft, revision=debate.ballot_revision)
        return templates.TemplateResponse(
            request=request,
            name="ballot_superseded.html",
            context=_form_context(tournament, debate, correction),
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=debate.round.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


def _form_context(
    tournament: Tournament,
    debate: DebateDetails,
    draft: DraftBallot,
) -> dict[str, object]:
    return {
        "tournament": tournament,
        "debate": debate,
        "draft": draft,
        "checked": draft.check(debate.teams),
        "allowed_points": Speech.allowed_points,
    }
