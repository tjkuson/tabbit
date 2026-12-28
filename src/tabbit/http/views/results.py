"""What the pages for results have in common, whatever the format."""

import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import result as crud
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating import debates
from tabbit.debating import wsdc
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_results
from tabbit.http.views.templating import templates


@final
@dataclass(frozen=True, slots=True)
class Refused:
    """What has to be put right on a page before it has a whole result."""

    reasons: Sequence[str]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Obstacle:
    """What has to be undone on another page before a result can be saved.

    `path` has the IDs in the address of that page.
    """

    reason: str
    remedy: str
    route_name: str
    path: Mapping[str, int]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Refusal:
    """Why what somebody typed cannot be saved as the result of a debate.

    `changes` has what happened to the debate after they opened the page. They can send
    it again once they have seen that.
    """

    changes: Sequence[str] = ()
    faults: Sequence[str] = ()
    obstacles: Sequence[Obstacle] = ()

    @property
    def can_replace(self) -> bool:
        """Say whether the same thing could be saved now that they have seen why not."""
        return len(self.faults) == 0 and len(self.obstacles) == 0

    @property
    def status(self) -> http.HTTPStatus:
        if len(self.changes) == 0 and len(self.obstacles) == 0:
            return http.HTTPStatus.UNPROCESSABLE_CONTENT
        else:
            return http.HTTPStatus.CONFLICT


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class ComparedPart:
    """A part of a debate's result, as it is saved and as somebody has typed it."""

    label: str
    saved: str
    typed: str

    @property
    def is_different(self) -> bool:
        return self.saved != self.typed


async def check_typed_result[Result: debates.Result](
    session: AsyncSession,
    debate: DebateDetails,
    typed: Result | Refused,
    *,
    revision: int,
    has_moved: bool = False,
    judge_changes: Sequence[str] = (),
) -> Result | Refusal:
    """Give the result that somebody typed, if it can be saved as the debate is now.

    `revision` is that of the debate when the page was opened, and `has_moved` says
    whether its teams were in other positions then.

    Raises what `decide` does if the result could not be for this debate.
    """
    withdrawals = _list_withdrawals(debate)
    if len(withdrawals) > 0:
        return Refusal(changes=judge_changes, obstacles=withdrawals)

    changes = [
        *_say_what_changed(debate, revision, has_moved=has_moved),
        *judge_changes,
    ]
    if isinstance(typed, Refused):
        return Refusal(changes=changes, faults=typed.reasons)

    if debates.decide(debate.debate, typed) == debate.debate:
        return typed if len(judge_changes) == 0 else Refusal(changes=judge_changes)

    obstacles = await _list_obstacles(session, debate, typed)
    if len(changes) == 0 and len(obstacles) == 0:
        return typed
    else:
        return Refusal(changes=changes, obstacles=obstacles)


def _say_what_changed(
    debate: DebateDetails,
    revision: int,
    *,
    has_moved: bool,
) -> list[str]:
    if revision == debate.revision:
        return []

    if debate.has_result:
        result = "its saved result is not the same as yours"
    else:
        result = "it has no saved result"
    changes = [f"This debate changed after you opened the page, and {result}."]
    if has_moved:
        changes.append(
            "Its teams or their positions were changed. Each team that is still in "
            "it keeps what you typed for it.",
        )
    return changes


def _list_withdrawals(debate: DebateDetails) -> list[Obstacle]:
    match debate.debate.outcome:
        case wsdc.Forfeit(withdrawn=withdrawn):
            return [
                Obstacle(
                    reason=f"{team.name} has withdrawn, so this debate is not held.",
                    remedy=f"Put {team.name} back",
                    route_name="team_page",
                    path={"team_id": team.id},
                )
                for team in debate.teams.values()
                if team.id in withdrawn
            ]
        case _:
            return []


async def _list_obstacles(
    session: AsyncSession,
    debate: DebateDetails,
    result: debates.Result,
) -> list[Obstacle]:
    try:
        await crud.check_result(session, debate, result, revision=debate.revision)
    except TabbitLaterRoundDrawnError:
        last_round = await crud.get_last_round_drawn_from(session, debate)
        return [
            Obstacle(
                reason="The next round has been drawn from the teams that advanced.",
                remedy=f"Delete the draw for {last_round.name}",
                route_name="round_page",
                path={"round_id": last_round.id},
            ),
        ]
    except TabbitDebateHasFeedbackError:
        return [
            Obstacle(
                reason="Somebody has given feedback on this debate, so it was held.",
                remedy="Delete the feedback",
                route_name="debate_feedback_page",
                path={"debate_id": debate.id},
            ),
        ]
    return []


def compare_with_saved(
    debate: DebateDetails,
    typed: debates.Result | Refused,
    other_parts: Sequence[ComparedPart] = (),
    *,
    revision: int,
) -> list[ComparedPart]:
    """Put a result saved since a page was opened beside the one typed on that page."""
    if revision == debate.revision or not debate.has_result:
        return []

    saved = describe_results(debate.debate)
    outcomes = describe_typed_result(debate, typed)
    teams = [
        ComparedPart(
            label=team.name,
            saved=saved[team.id],
            typed=outcomes.get(team.id, "no result yet"),
        )
        for team in debate.teams.values()
    ]
    return [*teams, *other_parts]


def describe_typed_result(
    debate: DebateDetails,
    typed: debates.Result | Refused,
) -> dict[int, str]:
    """Say how each team would do, or nothing if there is no whole result yet."""
    if isinstance(typed, Refused) or debate.is_forfeit:
        return {}
    return describe_results(debates.decide(debate.debate, typed))


def redirect_to_round(
    request: Request,
    tournament: Tournament,
    debate: DebateDetails,
) -> Response:
    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=debate.round.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


results_router: Final = APIRouter(
    prefix="/tournaments/{slug}/debates/{debate_id:int}/result/delete",
)


async def _get_debate_with_result(details: DebateDep) -> DebateDetails:
    if not details.has_result:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)
    return details


type DebateWithResultDep = Annotated[DebateDetails, Depends(_get_debate_with_result)]


@final
class DeleteResultForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: NonNegativeInt64


@results_router.get("")
async def delete_result_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateWithResultDep,
    session: SessionDep,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="delete_result.html",
        context={
            "tournament": tournament,
            "debate": debate,
            "is_deletable": await crud.is_result_deletable(session, debate),
        },
    )


@results_router.post("")
async def remove_result(
    request: Request,
    tournament: TournamentDep,
    debate: DebateWithResultDep,
    form: Annotated[DeleteResultForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await crud.delete_result(session, debate, revision=form.revision)
    except (TabbitDebateChangedError, TabbitLaterRoundDrawnError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return redirect_to_round(request, tournament, debate)
