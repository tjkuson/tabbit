"""Checking what somebody typed as the result of a debate, whatever the format."""

import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import result as crud
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.formats import Debate
from tabbit.debating.formats import Result
from tabbit.debating.formats import decide
from tabbit.http.views.formats import describe_results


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


async def decide_by_typed_result(
    session: AsyncSession,
    debate: DebateDetails,
    typed: Result | Refused,
    *,
    revision: int,
    has_moved: bool = False,
    judge_changes: Sequence[str] = (),
) -> Debate | Refusal:
    """Decide a debate by the result that somebody typed, if that can be saved.

    `revision` is that of the debate when the page was opened, and `has_moved` says
    whether its teams were in other positions then.

    Raises what `decide_debate` does if the result could not be for this debate.
    """
    withdrawals = _list_withdrawals(debate)
    if len(withdrawals) > 0:
        return Refusal(changes=judge_changes, obstacles=withdrawals)

    changes = [
        *_say_what_changed(debate, typed, revision, has_moved=has_moved),
        *judge_changes,
    ]
    if isinstance(typed, Refused):
        return Refusal(changes=changes, faults=typed.reasons)

    decided = await _decide_as_it_is_now(session, debate, typed)
    if isinstance(decided, Obstacle):
        return Refusal(changes=changes, obstacles=[decided])
    elif len(changes) > 0:
        return Refusal(changes=changes)
    else:
        return decided


def _say_what_changed(
    debate: DebateDetails,
    typed: Result | Refused,
    revision: int,
    *,
    has_moved: bool,
) -> list[str]:
    is_same = typed == debate.result
    if revision == debate.revision or (is_same and revision == debate.revision - 1):
        return []

    if is_same:
        result = "its saved result is the same as yours"
    elif debate.has_result:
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
    return [
        Obstacle(
            reason=f"{team.name} has withdrawn, so this debate is not held.",
            remedy=f"Put {team.name} back",
            route_name="team_page",
            path={"team_id": team.id},
        )
        for team in debate.teams.values()
        if team.id in debate.withdrawn_ids
    ]


async def _decide_as_it_is_now(
    session: AsyncSession,
    debate: DebateDetails,
    result: Result,
) -> Debate | Obstacle:
    """Decide a debate as if nothing had changed since the page was opened."""
    try:
        return await crud.decide_debate(
            session,
            debate,
            result,
            revision=debate.revision,
        )
    except TabbitLaterRoundDrawnError:
        last_round = await crud.get_last_round_drawn_from(session, debate)
        return Obstacle(
            reason="The next round has been drawn from the teams that advanced.",
            remedy=f"Delete the draw for {last_round.name}",
            route_name="round_page",
            path={"round_id": last_round.id},
        )
    except TabbitDebateHasFeedbackError:
        return Obstacle(
            reason="Somebody has given feedback on this debate, so it was held.",
            remedy="Delete the feedback",
            route_name="debate_feedback_page",
            path={"debate_id": debate.id},
        )


def compare_with_saved(
    debate: DebateDetails,
    typed: Result | Refused,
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
    typed: Result | Refused,
) -> dict[int, str]:
    """Say how each team would do, or nothing if there is no whole result yet."""
    if isinstance(typed, Refused) or debate.is_forfeit:
        return {}
    return describe_results(decide(debate.debate, typed, debate.roster))


def redirect_to_round(
    request: Request,
    tournament: Tournament,
    debate: DebateDetails,
) -> Response:
    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=debate.round.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
