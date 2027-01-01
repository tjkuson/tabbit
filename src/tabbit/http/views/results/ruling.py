"""The page where the adjudication core decides a debate that no panel did."""

import http
from typing import Annotated
from typing import Final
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

from tabbit.database.operations import result as crud
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.session import SessionDep
from tabbit.debating.formats import Debate
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.rulings import Ruling
from tabbit.debating.rulings import TabbitNoReasonError
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.results.typed_results import ComparedPart
from tabbit.http.views.results.typed_results import Refusal
from tabbit.http.views.results.typed_results import Refused
from tabbit.http.views.results.typed_results import compare_with_saved
from tabbit.http.views.results.typed_results import decide_by_typed_result
from tabbit.http.views.results.typed_results import redirect_to_round
from tabbit.http.views.templating import templates


async def _check_is_not_forfeit(details: DebateDep) -> None:
    if details.is_forfeit:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)


ruling_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/ruling",
)


@final
class RulingForm(BaseModel):
    """The teams that were ticked as winners. A browser sends no field for the others.

    `team_ids` has the teams that were in the debate when the page was opened.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    revision: NonNegativeInt64
    team_ids: list[PositiveInt64]
    winning_team_ids: list[PositiveInt64] = []
    reason: str = ""

    def check(self, debate: DebateDetails) -> Ruling | Refused:
        """Give the ruling, or what has to be put right before there is one.

        A team that has left the debate since the page was opened cannot win it.
        """
        have_left = set(self.team_ids) - set(_list_team_ids(debate))
        winning = set(self.winning_team_ids) - have_left
        winner_counts = _list_winner_counts(debate.debate)
        if len(winning) not in winner_counts:
            return Refused(
                [f"The number of teams ticked has to be {min(winner_counts)}."],
            )
        try:
            return Ruling(
                winning_team_ids=frozenset(winning),
                reason=self.reason,
            )
        except TabbitNoReasonError:
            return Refused(["A ruling needs a reason."])

    def has_same_teams_as(self, debate: DebateDetails) -> bool:
        return set(self.team_ids) == set(_list_team_ids(debate))


def _list_team_ids(debate: DebateDetails) -> list[int]:
    return [team.id for team in debate.teams.values()]


def _list_winner_counts(debate: Debate) -> range:
    """Give the smallest to the largest number of teams that can win a debate."""
    match debate:
        case british_parliamentary.PreliminaryDebate():
            return range(1)
        case wsdc.PreliminaryDebate() | australs.PreliminaryDebate():
            return range(3)
        case british_parliamentary.EliminationDebate(advancing_count=count):
            return range(count, count + 1)
        case (
            wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
            | australs.EliminationDebateBeforeToss()
            | australs.EliminationDebate()
        ):
            return range(1, 2)
        case _:  # pragma: no cover
            assert_never(debate)


@ruling_router.get("", dependencies=[Depends(_check_is_not_forfeit)])
async def ruling_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
) -> Response:
    match debate.result:
        case Ruling(winning_team_ids=saved_ids, reason=reason):
            draft = RulingForm(
                revision=debate.revision,
                team_ids=_list_team_ids(debate),
                winning_team_ids=[*saved_ids],
                reason=reason,
            )
        case _:
            draft = RulingForm(
                revision=debate.revision,
                team_ids=_list_team_ids(debate),
            )
    return templates.TemplateResponse(
        request=request,
        name="ruling.html",
        context={
            "tournament": tournament,
            "debate": debate,
            "winner_counts": _list_winner_counts(debate.debate),
            "draft": draft,
            "refusal": None,
            "comparison": [],
        },
    )


@ruling_router.post("")
async def save_ruling(
    request: Request,
    tournament: TournamentDep,
    debate: DebateDep,
    form: Annotated[RulingForm, Form()],
    session: SessionDep,
) -> Response:
    typed = form.check(debate)
    try:
        decided = await decide_by_typed_result(
            session,
            debate,
            typed,
            revision=form.revision,
            has_moved=not form.has_same_teams_as(debate),
        )
    except TabbitTeamNotInDebateError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    if isinstance(decided, Refusal):
        return templates.TemplateResponse(
            request=request,
            name="ruling.html",
            context={
                "tournament": tournament,
                "debate": debate,
                "winner_counts": _list_winner_counts(debate.debate),
                "draft": form,
                "refusal": decided,
                "comparison": compare_with_saved(
                    debate,
                    typed,
                    _compare_reasons(debate, form),
                    revision=form.revision,
                ),
            },
            status_code=decided.status,
        )

    await crud.save_decision(session, debate, decided)
    return redirect_to_round(request, tournament, debate)


def _compare_reasons(debate: DebateDetails, form: RulingForm) -> list[ComparedPart]:
    match debate.result:
        case Ruling(reason=reason):
            return [ComparedPart(label="Reason", saved=reason, typed=form.reason)]
        case _:
            return []
