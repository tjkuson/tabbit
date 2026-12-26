import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import Literal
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
from pydantic import Field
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
from tabbit.debating.judges import Availability
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import TabbitChairTakenError
from tabbit.debating.panels import TabbitConflictsNotAcceptedError
from tabbit.debating.panels import TabbitConflictsNotFoundError
from tabbit.debating.panels import TabbitJudgesElsewhereError
from tabbit.debating.panels import TabbitJudgesHaveFeedbackError
from tabbit.debating.panels import TabbitJudgesUnavailableError
from tabbit.debating.proposals import Proposal
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.panel import JudgeMove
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
class SameInstitutionAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["same_institution"]
    speaker_id: PositiveInt64
    institution_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithSpeaker:
        return panels.AcceptedConflictWithSpeaker(
            speaker_id=self.speaker_id,
            reason=judges.SameInstitution(institution_id=self.institution_id),
            level=self.level,
        )


@final
class JudgeInstitutionConflictAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["judge_institution_conflict"]
    speaker_id: PositiveInt64
    institution_id: PositiveInt64
    kind_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithSpeaker:
        reason = judges.JudgeInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )
        return panels.AcceptedConflictWithSpeaker(
            speaker_id=self.speaker_id,
            reason=reason,
            level=self.level,
        )


@final
class JudgeSpeakerConflictAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["judge_speaker_conflict"]
    speaker_id: PositiveInt64
    kind_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithSpeaker:
        return panels.AcceptedConflictWithSpeaker(
            speaker_id=self.speaker_id,
            reason=judges.JudgeSpeakerConflict(kind_id=self.kind_id),
            level=self.level,
        )


@final
class SpeakerInstitutionConflictAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["speaker_institution_conflict"]
    speaker_id: PositiveInt64
    institution_id: PositiveInt64
    kind_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithSpeaker:
        reason = judges.SpeakerInstitutionConflict(
            institution_id=self.institution_id,
            kind_id=self.kind_id,
        )
        return panels.AcceptedConflictWithSpeaker(
            speaker_id=self.speaker_id,
            reason=reason,
            level=self.level,
        )


@final
class JudgeJudgeConflictAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["judge_judge_conflict"]
    other_judge_id: PositiveInt64
    kind_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithJudge:
        return panels.AcceptedConflictWithJudge(
            other_judge_id=JudgeId(self.other_judge_id),
            reason=judges.JudgeJudgeConflict(kind_id=self.kind_id),
            level=self.level,
        )


@final
class SharedInstitutionAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Literal["shared_institution"]
    other_judge_id: PositiveInt64
    institution_id: PositiveInt64
    level: ConflictLevel

    def to_domain(self) -> panels.AcceptedConflictWithJudge:
        return panels.AcceptedConflictWithJudge(
            other_judge_id=JudgeId(self.other_judge_id),
            reason=judges.SharedInstitution(institution_id=self.institution_id),
            level=self.level,
        )


type Acceptance = Annotated[
    SameInstitutionAcceptance
    | JudgeInstitutionConflictAcceptance
    | JudgeSpeakerConflictAcceptance
    | SpeakerInstitutionConflictAcceptance
    | JudgeJudgeConflictAcceptance
    | SharedInstitutionAcceptance,
    Field(discriminator="reason"),
]


@final
@dataclass(frozen=True, slots=True)
class ConflictInWords:
    """A conflict as a director reads it, and what a form sends to accept it."""

    judge: Judge
    between: str
    reason: str
    level: ConflictLevel
    acceptance: Acceptance


@final
@dataclass(frozen=True, slots=True)
class Names:
    """What a conflict's IDs stand for."""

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
        match conflict:
            case judges.ConflictWithSpeaker():
                return self._with_speaker_in_words(conflict)
            case judges.ConflictWithJudge():
                return self._with_judge_in_words(conflict)
            case _:  # pragma: no cover
                assert_never(conflict)

    def _with_speaker_in_words(
        self,
        conflict: judges.ConflictWithSpeaker,
    ) -> ConflictInWords:
        speaker_id = conflict.speaker.id
        match conflict.reason:
            case judges.SameInstitution(institution_id=institution_id):
                reason = f"both from {self.institutions[institution_id].name}"
                acceptance = SameInstitutionAcceptance(
                    reason="same_institution",
                    speaker_id=speaker_id,
                    institution_id=institution_id,
                    level=conflict.level,
                )
            case judges.JudgeInstitutionConflict(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                kind = self.kinds[kind_id].name
                reason = f"{kind}, {self.institutions[institution_id].name}"
                acceptance = JudgeInstitutionConflictAcceptance(
                    reason="judge_institution_conflict",
                    speaker_id=speaker_id,
                    institution_id=institution_id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case judges.JudgeSpeakerConflict(kind_id=kind_id):
                reason = self.kinds[kind_id].name
                acceptance = JudgeSpeakerConflictAcceptance(
                    reason="judge_speaker_conflict",
                    speaker_id=speaker_id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case judges.SpeakerInstitutionConflict(
                institution_id=institution_id,
                kind_id=kind_id,
            ):
                kind = self.kinds[kind_id].name
                institution = self.institutions[institution_id].name
                reason = f"{kind}, {institution}, recorded for the speaker"
                acceptance = SpeakerInstitutionConflictAcceptance(
                    reason="speaker_institution_conflict",
                    speaker_id=speaker_id,
                    institution_id=institution_id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        judge = self.judges[conflict.judge_id]
        speaker = self.speakers[speaker_id]
        team = self.teams[conflict.speaker.team_id]
        return ConflictInWords(
            judge=judge,
            between=f"{judge.name} and {speaker.name} ({team.name})",
            reason=reason,
            level=conflict.level,
            acceptance=acceptance,
        )

    def _with_judge_in_words(
        self,
        conflict: judges.ConflictWithJudge,
    ) -> ConflictInWords:
        judge = self.judges[conflict.judge_id]
        other_judge = self.judges[conflict.other_judge_id]
        match conflict.reason:
            case judges.SharedInstitution(institution_id=institution_id):
                reason = f"both linked to {self.institutions[institution_id].name}"
                acceptance = SharedInstitutionAcceptance(
                    reason="shared_institution",
                    other_judge_id=other_judge.id,
                    institution_id=institution_id,
                    level=conflict.level,
                )
            case judges.JudgeJudgeConflict(kind_id=kind_id):
                reason = self.kinds[kind_id].name
                acceptance = JudgeJudgeConflictAcceptance(
                    reason="judge_judge_conflict",
                    other_judge_id=other_judge.id,
                    kind_id=kind_id,
                    level=conflict.level,
                )
            case _:  # pragma: no cover
                assert_never(conflict.reason)
        return ConflictInWords(
            judge=judge,
            between=f"{judge.name} and {other_judge.name}",
            reason=reason,
            level=conflict.level,
            acceptance=acceptance,
        )


@final
@dataclass(frozen=True, slots=True)
class SeatedJudge:
    judge: Judge
    role: JudgeRole
    availability: Availability
    accepted_conflicts: Sequence[ConflictInWords]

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

    @classmethod
    def of_debate(
        cls,
        debate: DebateDetails,
        places: Sequence[JudgePlace],
        names: Names,
    ) -> Self:
        seats = [
            panels.Seat(debate_id=DebateId(debate.id), role=role) for role in JudgeRole
        ]
        from_the_chair_down = [
            SeatedJudge(
                judge=judge_place.judge,
                role=seat.role,
                availability=judge_place.availability,
                accepted_conflicts=[
                    names.put_in_words(conflict)
                    for conflict in judge_place.accepted_conflicts
                ],
            )
            for seat in seats
            for judge_place in places
            if judge_place.place == seat
        ]
        conflicts_to_accept = [
            names.put_in_words(conflict)
            for judge_place in places
            if judge_place.place in seats and not debate.has_ballot
            for conflict in judge_place.unaccepted_conflicts
            if not _is_repeat(conflict)
        ]
        can_join = [
            judge_place.judge
            for judge_place in places
            if judge_place.place == panels.Unplaced()
            and (
                judge_place.availability == Availability.AVAILABLE or debate.has_ballot
            )
        ]
        return cls(
            debate=debate,
            judges=from_the_chair_down,
            conflicts_to_accept=conflicts_to_accept,
            can_join=can_join,
        )

    @property
    def has_chair(self) -> bool:
        return any(seated.role == JudgeRole.CHAIR for seated in self.judges)

    @property
    def needs_chair(self) -> bool:
        return not self.debate.has_ballot and not self.has_chair

    @property
    def free_roles(self) -> list[JudgeRole]:
        """List the roles that a judge can be given. A debate has one chair."""
        return [
            role for role in JudgeRole if role != JudgeRole.CHAIR or not self.has_chair
        ]

    @property
    def absent_judges(self) -> list[SeatedJudge]:
        if self.debate.has_ballot:
            return []
        return [
            seated
            for seated in self.judges
            if seated.availability != Availability.AVAILABLE
        ]


@final
@dataclass(frozen=True, slots=True)
class ProposedJudge:
    """A judge in their proposed role, with how often they have judged each team."""

    judge: Judge
    role: JudgeRole
    conflicts: Sequence[ConflictInWords]
    judged_before: Sequence[tuple[TeamDetails, int]]


@final
@dataclass(frozen=True, slots=True)
class PassedOverJudge:
    """A judge who is passed over as a debate's chair, with the conflicts in words."""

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
            seated=Panel.of_debate(debate, places, names).judges,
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
    accepting: list[Json[Acceptance]] = []


@final
class RoleForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: JudgeRole


@final
class AcceptConflictsForm(BaseModel):
    """The conflicts that the page showed for a seat, which the director accepted."""

    model_config = ConfigDict(extra="forbid")

    accepting: list[Json[Acceptance]]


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

    places = await crud.list_judge_places(session, round_.id)
    names = Names.in_round(places, debates, institutions, kinds)
    with_feedback = await feedback_crud.list_judges_with_feedback(session, round_.id)
    return templates.TemplateResponse(
        request=request,
        name="panels.html",
        context={
            "tournament": tournament,
            "round": round_,
            "panels": [Panel.of_debate(debate, places, names) for debate in debates],
            "judges_with_feedback": with_feedback,
            "debate_names": debate_names,
            "scores": {
                judge_place.judge.id: judge_place.score_in_round
                for judge_place in places
            },
            "spare_judges": [
                judge_place.judge
                for judge_place in places
                if judge_place.place == panels.Unplaced()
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
    if shown != seats or round_.progress.ballots > 0:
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
    """Put a judge who is on no debate on to this one, or ask about their conflicts."""
    move = panels.Move(
        origin=panels.Unplaced(),
        destination=panels.Seat(debate_id=DebateId(debate.id), role=form.role),
        accepting=frozenset(acceptance.to_domain() for acceptance in form.accepting),
    )
    round_id = debate.round.id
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
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
