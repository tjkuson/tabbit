import http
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
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import feedback as feedback_crud
from tabbit.database.operations import panel as crud
from tabbit.database.operations import proposal as proposal_crud
from tabbit.database.operations.proposal import TabbitProposalOutOfDateError
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.judge import JudgePlace
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.session import SessionDep
from tabbit.debating import judges
from tabbit.debating import panels
from tabbit.debating.debates import DebateId
from tabbit.debating.judges import Availability
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panels import TabbitBallotsEnteredError
from tabbit.debating.panels import TabbitChairTakenError
from tabbit.debating.panels import TabbitConflictsNotAcceptedError
from tabbit.debating.panels import TabbitConflictsNotFoundError
from tabbit.debating.panels import TabbitJudgesElsewhereError
from tabbit.debating.panels import TabbitJudgesHaveBallotsError
from tabbit.debating.panels import TabbitJudgesHaveFeedbackError
from tabbit.debating.panels import TabbitJudgesUnavailableError
from tabbit.debating.proposals import Proposal
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.panel import AcceptedConflict
from tabbit.http.api.schemas.panel import JudgeMove
from tabbit.http.api.schemas.panel import accepted_conflict_from_domain
from tabbit.http.api.schemas.proposal import ProposedMove
from tabbit.http.views.dependencies import BreakDebateNamesDep
from tabbit.http.views.dependencies import ConflictKindsDep
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import ShownSeat
from tabbit.http.views.templating import templates

panels_router: Final = APIRouter(prefix="/tournaments/{slug}")


@final
@dataclass(frozen=True, slots=True)
class ConflictInWords:
    judge: Judge
    between: str
    reason: str
    level: ConflictLevel
    acceptance: AcceptedConflict


@final
@dataclass(frozen=True, slots=True)
class Names:
    judges: Mapping[int, Judge]
    speakers: Mapping[int, Speaker]
    teams: Mapping[int, TeamDetails]
    institutions: Mapping[int, Institution]
    kinds: Mapping[int, ConflictKind]

    @classmethod
    def in_round(
        cls,
        places: Sequence[JudgePlace],
        debates: Sequence[DebateDetails],
        institutions: Sequence[Institution],
        kinds: Sequence[ConflictKind],
    ) -> Self:
        teams = [team for debate in debates for team in debate.teams.values()]
        speakers = [speaker for team in teams for speaker in team.speakers]
        return cls(
            judges={judge_place.judge.id: judge_place.judge for judge_place in places},
            speakers={speaker.id: speaker for speaker in speakers},
            teams={team.id: team for team in teams},
            institutions={institution.id: institution for institution in institutions},
            kinds={kind.id: kind for kind in kinds},
        )

    def put_in_words(self, conflict: judges.Conflict) -> ConflictInWords:
        judge = self.judges[conflict.judge_id]
        match conflict:
            case judges.ConflictWithSpeaker():
                speaker = self.speakers[conflict.speaker.id]
                team = self.teams[conflict.speaker.team_id]
                between = f"{judge.name} and {speaker.name} ({team.name})"
            case judges.ConflictWithJudge():
                other_judge = self.judges[conflict.other_judge_id]
                between = f"{judge.name} and {other_judge.name}"
            case _:  # pragma: no cover
                assert_never(conflict)
        return ConflictInWords(
            judge=judge,
            between=between,
            reason=self._put_reason_in_words(conflict.reason),
            level=conflict.level,
            acceptance=accepted_conflict_from_domain(conflict.as_accepted()),
        )

    def _put_reason_in_words(
        self,
        reason: judges.ReasonWithSpeaker | judges.ReasonWithJudge,
    ) -> str:
        match reason:
            case judges.SameInstitution():
                return f"both from {self.institutions[reason.institution_id].name}"
            case judges.SharedInstitution():
                return f"both linked to {self.institutions[reason.institution_id].name}"
            case judges.JudgeInstitutionConflict():
                kind = self.kinds[reason.kind_id].name
                return f"{kind}, {self.institutions[reason.institution_id].name}"
            case judges.SpeakerInstitutionConflict():
                kind = self.kinds[reason.kind_id].name
                institution = self.institutions[reason.institution_id].name
                return f"{kind}, {institution}, recorded for the speaker"
            case judges.JudgeSpeakerConflict() | judges.JudgeJudgeConflict():
                return self.kinds[reason.kind_id].name
            case _:  # pragma: no cover
                assert_never(reason)


@final
@dataclass(frozen=True, slots=True)
class SeatedJudge:
    judge: Judge
    role: JudgeRole
    availability: Availability
    other_roles: Sequence[JudgeRole]
    has_given_ballot: bool
    accepted_conflicts: Sequence[ConflictInWords]

    @classmethod
    def list_on_debate(
        cls,
        debate: DebateDetails,
        places: Sequence[JudgePlace],
        names: Names,
    ) -> list[Self]:
        """List the judges on a debate, from the chair down."""
        return [
            cls(
                judge=judge_place.judge,
                role=role,
                availability=judge_place.availability,
                other_roles=judge_place.other_roles,
                has_given_ballot=judge_place.has_given_ballot,
                accepted_conflicts=[
                    names.put_in_words(conflict)
                    for conflict in judge_place.accepted_conflicts
                ],
            )
            for role in JudgeRole
            for judge_place in places
            if judge_place.place
            == panels.Seat(debate_id=DebateId(debate.id), role=role)
        ]

    @property
    def is_above_highest_role(self) -> bool:
        return self.role.outranks(self.judge.highest_role)


def _is_repeat(conflict: judges.Conflict) -> bool:
    """Say whether this is a conflict between two judges, as the later one has it.

    Each of the two has the conflict with the other, so it is among the conflicts
    of both.
    """
    return (
        isinstance(conflict, judges.ConflictWithJudge)
        and conflict.other_judge_id < conflict.judge_id
    )


@final
@dataclass(frozen=True, slots=True)
class Panel:
    """A debate, its judges from the chair down, and the judges who can join them."""

    debate: DebateDetails
    judges: Sequence[SeatedJudge]
    conflicts_to_accept: Sequence[ConflictInWords]
    can_join: Sequence[Judge]
    roles_to_join: Sequence[JudgeRole]

    @classmethod
    def of_debate(
        cls,
        debate: DebateDetails,
        places: Sequence[JudgePlace],
        roles_to_join: Sequence[JudgeRole],
        names: Names,
    ) -> Self:
        seats = [
            panels.Seat(debate_id=DebateId(debate.id), role=role) for role in JudgeRole
        ]
        conflicts_to_accept = [
            names.put_in_words(conflict)
            for judge_place in places
            if judge_place.place in seats and not debate.is_decided
            for conflict in judge_place.unaccepted_conflicts
            if not _is_repeat(conflict)
        ]
        can_join = [
            judge_place.judge
            for judge_place in places
            if judge_place.is_free
            and not debate.is_forfeit
            and (
                judge_place.availability == Availability.AVAILABLE or debate.is_decided
            )
        ]
        return cls(
            debate=debate,
            judges=SeatedJudge.list_on_debate(debate, places, names),
            conflicts_to_accept=conflicts_to_accept,
            can_join=can_join,
            roles_to_join=roles_to_join,
        )

    @property
    def has_ballots(self) -> bool:
        return any(seated.has_given_ballot for seated in self.judges)

    @property
    def has_chair(self) -> bool:
        return any(seated.role == JudgeRole.CHAIR for seated in self.judges)

    @property
    def needs_chair(self) -> bool:
        return not self.debate.is_decided and not self.has_chair

    @property
    def absent_judges(self) -> list[SeatedJudge]:
        if self.debate.is_decided:
            return []
        return [
            seated
            for seated in self.judges
            if seated.availability != Availability.AVAILABLE
        ]


@final
@dataclass(frozen=True, slots=True)
class ProposedJudge:
    judge: Judge
    role: JudgeRole
    conflicts: Sequence[ConflictInWords]
    judged_before: Sequence[tuple[TeamDetails, int]]


@final
@dataclass(frozen=True, slots=True)
class PassedOverJudge:
    judge: Judge
    conflicts: Sequence[ConflictInWords]
    chair_conflicts_if_swapped: Sequence[ConflictInWords]


@final
@dataclass(frozen=True, slots=True)
class ProposedPanel:
    """A debate, its judges, and those proposed for it, both from the chair down."""

    debate: DebateDetails
    seated: Sequence[SeatedJudge]
    proposed: Sequence[ProposedJudge]
    passed_over: Sequence[PassedOverJudge]

    @classmethod
    def of_debate(
        cls,
        debate: DebateDetails,
        places: Sequence[JudgePlace],
        proposal: Proposal,
        names: Names,
    ) -> Self:
        seats = [
            panels.Seat(debate_id=DebateId(debate.id), role=role) for role in JudgeRole
        ]
        return cls(
            debate=debate,
            seated=SeatedJudge.list_on_debate(debate, places, names),
            proposed=[
                ProposedJudge(
                    judge=names.judges[judge_id],
                    role=seat.role,
                    conflicts=[
                        names.put_in_words(conflict) for conflict in proposed.conflicts
                    ],
                    judged_before=[
                        (names.teams[team_id], times)
                        for team_id, times in sorted(proposed.judged_before.items())
                    ],
                )
                for seat in seats
                for judge_id, proposed in proposal.seats.items()
                if proposed.seat == seat
            ],
            passed_over=[
                PassedOverJudge(
                    judge=names.judges[passed_over.judge_id],
                    conflicts=[
                        names.put_in_words(conflict)
                        for conflict in passed_over.conflicts
                    ],
                    chair_conflicts_if_swapped=[
                        names.put_in_words(conflict)
                        for conflict in passed_over.chair_conflicts_if_swapped
                    ],
                )
                for passed_over in proposal.passed_over
                if passed_over.debate_id == debate.id
            ],
        )

    @property
    def has_chair(self) -> bool:
        roles = [judge.role for judge in (*self.seated, *self.proposed)]
        return JudgeRole.CHAIR in roles


@final
class AddJudgeForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_id: PositiveInt64
    role: JudgeRole
    accepting: list[Json[AcceptedConflict]] = []


@final
class RoleForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: JudgeRole


@final
class AcceptConflictsForm(BaseModel):
    """The conflicts that the page showed for a seat, which the director accepted."""

    model_config = ConfigDict(extra="forbid")

    accepting: list[Json[AcceptedConflict]]


@final
class TakeEveryJudgeOffForm(BaseModel):
    """The seats that the page showed on the round's debates."""

    model_config = ConfigDict(extra="forbid")

    seats: list[Json[ShownSeat]]


@final
class ProposedMovesForm(BaseModel):
    """The moves that the page proposed, which the form sends back."""

    model_config = ConfigDict(extra="forbid")

    moves: list[Json[JudgeMove]]


@panels_router.get("/rounds/{round_id:int}/draw/judges")
async def panels_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    debate_names: BreakDebateNamesDep,
    session: SessionDep,
) -> Response:
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    round_panels = await crud.get_round_panels(session, round_.id)
    places = round_panels.places
    names = Names.in_round(places, debates, institutions, kinds)
    with_feedback = await feedback_crud.list_judges_with_feedback(session, round_.id)
    with_places_left = await crud.list_panels_with_places_left(session, round_.id)
    return templates.TemplateResponse(
        request=request,
        name="panels.html",
        context={
            "tournament": tournament,
            "round": round_,
            "panels": [
                Panel.of_debate(
                    debate,
                    places,
                    round_panels.roles_to_join[DebateId(debate.id)],
                    names,
                )
                for debate in debates
            ],
            "with_places_left": with_places_left,
            "judges_with_feedback": with_feedback,
            "debate_names": debate_names,
            "scores": {
                judge_place.judge.id: judge_place.score_in_round
                for judge_place in places
            },
            "spare_judges": [
                judge_place.judge
                for judge_place in places
                if judge_place.is_free
                and judge_place.availability == Availability.AVAILABLE
            ],
        },
    )


@panels_router.post("/rounds/{round_id:int}/draw/judges/delete")
async def take_every_judge_off(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[TakeEveryJudgeOffForm, Form()],
    session: SessionDep,
) -> Response:
    """Take every judge off a round's debates, so that its draw can be deleted.

    They stay once a debate has been held, because its panel records who judged.
    """
    seats = await crud.list_seats(session, round_.id)
    shown = {JudgeId(seat.judge_id): seat.to_domain() for seat in form.seats}
    if shown != seats or round_.progress.held > 0:
        raise HTTPException(http.HTTPStatus.CONFLICT)

    moves = {
        judge_id: panels.Move(
            origin=seat,
            destination=panels.Unplaced(),
            accepting=frozenset(),
        )
        for judge_id, seat in seats.items()
    }
    await _move_judges(session, round_.id, moves)
    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@panels_router.get("/rounds/{round_id:int}/draw/judges/proposal")
async def proposal_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    session: SessionDep,
) -> Response:
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if len(debates) == 0:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    proposal = await proposal_crud.get_proposal(session, round_.id)
    places = await crud.list_judge_places(session, round_.id)
    names = Names.in_round(places, debates, institutions, kinds)
    details = {debate.id: debate for debate in debates}
    return templates.TemplateResponse(
        request=request,
        name="proposal.html",
        context={
            "tournament": tournament,
            "round": round_,
            "levels": [
                [
                    ProposedPanel.of_debate(details[debate_id], places, proposal, names)
                    for debate_id in level
                ]
                for level in proposal.to_hold_by_importance
            ],
            "proposed_to_chair": {
                judge_id: details[proposed.seat.debate_id]
                for judge_id, proposed in proposal.seats.items()
                if proposed.seat.role == JudgeRole.CHAIR
            },
            "moves": [
                ProposedMove.from_domain(judge_id, proposed)
                for judge_id, proposed in proposal.seats.items()
            ],
            "left_out": [names.judges[judge_id] for judge_id in proposal.left_out],
            "scores": {
                judge_place.judge.id: judge_place.score_in_round
                for judge_place in places
            },
        },
    )


@panels_router.post("/rounds/{round_id:int}/draw/judges/proposal")
async def make_proposed_moves(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[ProposedMovesForm, Form()],
    session: SessionDep,
) -> Response:
    """Put judges on the debates proposed for them, if that is what the page showed."""
    shown = {JudgeId(move.judge_id): move.to_domain() for move in form.moves}
    try:
        await proposal_crud.make_proposed_moves(session, round_.id, shown)
    except TabbitProposalOutOfDateError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("panels_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@panels_router.post("/debates/{debate_id:int}/judges")
async def add_judge(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    form: Annotated[AddJudgeForm, Form()],
    session: SessionDep,
) -> Response:
    """Put a free judge on a debate, or ask about their conflicts with it."""
    round_id = debate.round.id
    free_judges = {
        entry.judge.id: entry.place
        for entry in await crud.list_judge_places(session, round_id)
        if entry.is_free
    }
    if debate.is_forfeit or form.judge_id not in free_judges:
        raise HTTPException(http.HTTPStatus.CONFLICT)

    move = panels.Move(
        origin=free_judges[form.judge_id],
        destination=panels.Seat(debate_id=DebateId(debate.id), role=form.role),
        accepting=frozenset(acceptance.to_domain() for acceptance in form.accepting),
    )
    try:
        await _move_judges(session, round_id, {JudgeId(form.judge_id): move})
    except TabbitConflictsNotAcceptedError as exc:
        debates = await debate_crud.list_debate_details_in_round(session, round_id)
        places = await crud.list_judge_places(session, round_id)
        names = Names.in_round(places, debates, institutions, kinds)
        return templates.TemplateResponse(
            request=request,
            name="accept_conflicts.html",
            context={
                "tournament": tournament,
                "debate": debate,
                "judge_id": form.judge_id,
                "role": form.role,
                "conflicts": [
                    names.put_in_words(conflict) for conflict in exc.conflicts
                ],
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("panels_page", slug=tournament.slug, round_id=round_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@panels_router.post("/debates/{debate_id:int}/judges/{judge_id:int}/role")
async def change_role(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judge_id: PositiveInt64,
    form: Annotated[RoleForm, Form()],
    session: SessionDep,
) -> Response:
    seat = panels.Seat(debate_id=DebateId(debate.id), role=form.role)
    await _move_seated_judge(session, debate, JudgeId(judge_id), seat)
    return RedirectResponse(
        request.url_for(
            "panels_page",
            slug=tournament.slug,
            round_id=debate.round.id,
        ),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@panels_router.post("/debates/{debate_id:int}/judges/{judge_id:int}/delete")
async def take_judge_off(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    await _move_seated_judge(session, debate, JudgeId(judge_id), panels.Unplaced())
    return RedirectResponse(
        request.url_for(
            "panels_page",
            slug=tournament.slug,
            round_id=debate.round.id,
        ),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@panels_router.post("/debates/{debate_id:int}/judges/{judge_id:int}/accepted-conflicts")
async def accept_seated_conflicts(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    judge_id: PositiveInt64,
    form: Annotated[AcceptConflictsForm, Form()],
    session: SessionDep,
) -> Response:
    """Accept conflicts that came about after a judge was put on a debate."""
    try:
        accepted_id = await crud.accept_conflicts(
            session,
            DebateId(debate.id),
            JudgeId(judge_id),
            [acceptance.to_domain() for acceptance in form.accepting],
        )
    except TabbitConflictsNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    if accepted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return RedirectResponse(
        request.url_for(
            "panels_page",
            slug=tournament.slug,
            round_id=debate.round.id,
        ),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _move_seated_judge(
    session: AsyncSession,
    debate: DebateDetails,
    judge_id: JudgeId,
    destination: panels.Place,
) -> None:
    """Move a judge who is on a debate to another role in it, or off it."""
    seats = await crud.list_seats(session, debate.round.id)
    on_debate = {
        seated_id: seat
        for seated_id, seat in seats.items()
        if seat.debate_id == debate.id
    }
    if judge_id not in on_debate:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    origin = on_debate[judge_id]
    if origin == destination:
        return

    move = panels.Move(origin=origin, destination=destination, accepting=frozenset())
    await _move_judges(session, debate.round.id, {judge_id: move})


async def _move_judges(
    session: AsyncSession,
    round_id: int,
    moves: Mapping[JudgeId, panels.Move],
) -> None:
    """Move judges, unless the page that asked was out of date.

    Raises:
        TabbitConflictsNotAcceptedError: If a move does not accept every conflict.
    """
    try:
        await crud.move_judges(session, round_id, moves)
    except (
        TabbitJudgesNotFoundError,
        TabbitOtherDrawError,
        TabbitJudgesElsewhereError,
        TabbitChairTakenError,
        TabbitJudgesUnavailableError,
        TabbitConflictsNotFoundError,
        TabbitJudgesHaveFeedbackError,
        TabbitJudgesHaveBallotsError,
        TabbitTeamWithdrewError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitBallotsEnteredError as exc:
        raise HTTPException(
            http.HTTPStatus.UNPROCESSABLE_CONTENT,
            "A judge who is not in the debate's result cannot have a vote in it.",
        ) from exc
