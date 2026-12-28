"""What a tournament of each format can choose for itself."""

import http
from collections.abc import Sequence
from typing import Annotated
from typing import Final
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.operations import tournament as crud
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.database.session import SessionDep
from tabbit.debating.breaks import BestTeams
from tabbit.debating.breaks import InstitutionCap
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.marks import MarkRange
from tabbit.debating.marks import MarkStep
from tabbit.debating.marks import TabbitMarkRangeError
from tabbit.debating.regulations import TabbitBallotCountInUseError
from tabbit.debating.regulations import TabbitBreakRuleInUseError
from tabbit.debating.regulations import TabbitDrawMethodInUseError
from tabbit.debating.regulations import TabbitGivenMarksNotAllowedError
from tabbit.http.api.schemas.australs import AustralsMarkLimit
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import read_nested_form
from tabbit.http.views.templating import templates

regulations_router: Final = APIRouter(prefix="/tournaments/{slug}/regulations")


@final
class WsdcForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draw_method: wsdc.DrawMethod
    ballot_count: wsdc.BallotCount

    @classmethod
    def from_domain(cls, regulations: wsdc.Regulations) -> Self:
        return cls(
            draw_method=regulations.draw_method,
            ballot_count=regulations.ballot_count,
        )

    def to_domain(self) -> wsdc.Regulations:
        return wsdc.Regulations(
            draw_method=self.draw_method,
            ballot_count=self.ballot_count,
        )


@final
class MarksForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lowest: AustralsMarkLimit
    highest: AustralsMarkLimit
    step: MarkStep

    @classmethod
    def from_domain(cls, allowed: MarkRange) -> Self:
        return cls(lowest=allowed.lowest, highest=allowed.highest, step=allowed.step)

    def to_domain(self) -> MarkRange:
        return MarkRange(self.lowest, self.highest, self.step)


@final
class AustralsForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    substantive: MarksForm
    reply: MarksForm
    team_ranking: australs.TeamRanking
    pull_up: australs.PullUp
    break_rule: Literal["best_teams", "institution_cap"]
    most_teams: PositiveInt64
    wins_to_replace: NonNegativeInt64
    most_iron_person_rounds: NonNegativeInt64
    most_missed_rounds: NonNegativeInt64

    @classmethod
    def from_domain(cls, regulations: australs.Regulations) -> Self:
        rule = regulations.break_rule
        match rule:
            case BestTeams():
                break_rule = "best_teams"
                cap = australs.usual_institution_cap()
            case InstitutionCap():
                break_rule = "institution_cap"
                cap = rule
            case _:  # pragma: no cover
                assert_never(rule)
        return cls(
            substantive=MarksForm.from_domain(regulations.marking.substantive),
            reply=MarksForm.from_domain(regulations.marking.reply),
            team_ranking=regulations.team_ranking,
            pull_up=regulations.pull_up,
            break_rule=break_rule,
            most_teams=cap.most_teams,
            wins_to_replace=cap.wins_to_replace,
            most_iron_person_rounds=regulations.most_iron_person_rounds,
            most_missed_rounds=regulations.most_missed_rounds,
        )

    def to_domain(self) -> australs.Regulations:
        match self.break_rule:
            case "best_teams":
                break_rule = BestTeams()
            case "institution_cap":
                break_rule = InstitutionCap(
                    most_teams=self.most_teams,
                    wins_to_replace=self.wins_to_replace,
                )
            case _:  # pragma: no cover
                assert_never(self.break_rule)
        return australs.Regulations(
            marking=australs.MarkingScale(
                substantive=self.substantive.to_domain(),
                reply=self.reply.to_domain(),
            ),
            team_ranking=self.team_ranking,
            pull_up=self.pull_up,
            break_rule=break_rule,
            most_iron_person_rounds=self.most_iron_person_rounds,
            most_missed_rounds=self.most_missed_rounds,
        )


type RegulationsForm = WsdcForm | AustralsForm


async def _read_form(request: Request, tournament: TournamentDep) -> RegulationsForm:
    regulations = tournament.regulations
    match regulations:
        case british_parliamentary.Regulations():
            raise HTTPException(http.HTTPStatus.NOT_FOUND)
        case wsdc.Regulations():
            return await read_nested_form(request, WsdcForm)
        case australs.Regulations():
            return await read_nested_form(request, AustralsForm)
        case _:  # pragma: no cover
            assert_never(regulations)


@regulations_router.get("")
async def regulations_page(request: Request, tournament: TournamentDep) -> Response:
    regulations = tournament.regulations
    match regulations:
        case british_parliamentary.Regulations():
            raise HTTPException(http.HTTPStatus.NOT_FOUND)
        case wsdc.Regulations():
            form = WsdcForm.from_domain(regulations)
        case australs.Regulations():
            form = AustralsForm.from_domain(regulations)
        case _:  # pragma: no cover
            assert_never(regulations)
    return _show(request, tournament, form, refusals=[])


@regulations_router.post("")
async def change_regulations(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[RegulationsForm, Depends(_read_form)],
    session: SessionDep,
) -> Response:
    try:
        tournament_patch = TournamentPatch(regulations=form.to_domain())
        await crud.patch_tournament(session, tournament.id, tournament_patch)
    except TabbitMarkRangeError:
        refusal = "The lowest mark cannot be above the highest."
    except australs.TabbitTotalsCannotDifferError:
        refusal = "Judges would have to give every team the same marks."
    except TabbitDrawMethodInUseError:
        refusal = "A preliminary round is already drawn in another way."
    except TabbitGivenMarksNotAllowedError:
        refusal = "Judges have given marks that would not be on the scale."
    except TabbitBallotCountInUseError:
        refusal = (
            "An elimination round has teams that were ranked by how ballots are "
            "counted now."
        )
    except TabbitBreakRuleInUseError:
        refusal = "An elimination round has teams that broke by the current rules."
    else:
        return RedirectResponse(
            request.url_for("regulations_page", slug=tournament.slug),
            status_code=http.HTTPStatus.SEE_OTHER,
        )
    return _show(request, tournament, form, refusals=[refusal])


def _show(
    request: Request,
    tournament: Tournament,
    form: RegulationsForm,
    *,
    refusals: Sequence[str],
) -> Response:
    match form:
        case WsdcForm():
            page = "wsdc_regulations.html"
            choices = {
                "draw_methods": wsdc.DrawMethod,
                "ballot_counts": wsdc.BallotCount,
            }
        case AustralsForm():
            page = "australs_regulations.html"
            choices = {
                "mark_steps": MarkStep,
                "team_rankings": australs.TeamRanking,
                "pull_ups": australs.PullUp,
            }
        case _:  # pragma: no cover
            assert_never(form)
    return templates.TemplateResponse(
        request=request,
        name=page,
        context={
            **choices,
            "tournament": tournament,
            "chosen": form,
            "refusals": refusals,
        },
        status_code=(
            http.HTTPStatus.CONFLICT if len(refusals) > 0 else http.HTTPStatus.OK
        ),
    )
