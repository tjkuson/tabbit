import collections
import http
import itertools
from collections.abc import Mapping
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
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
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Json
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations.debate import list_debate_details_in_round
from tabbit.database.operations.draw import TabbitRoundHasJudgesError
from tabbit.database.operations.draw import TabbitRoundHasResultsError
from tabbit.database.operations.draw import check_draw_deletion
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.edit_draw import edit_draw
from tabbit.database.operations.feedback import list_debates_with_feedback
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.team import TeamAvailability
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.debates import DebateId
from tabbit.debating.draw_edits import Edit
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import ShownDebate
from tabbit.http.views.templating import templates

edit_draw_router: Final = APIRouter(
    prefix="/tournaments/{slug}/rounds/{round_id:int}/draw/teams",
)


@final
@dataclass(frozen=True, slots=True)
class ChosenTeams:
    """A debate's teams in order of position, and the revision that the page showed."""

    team_ids: Sequence[int]
    revision: int

    @classmethod
    def as_drawn(cls, debate: DebateDetails) -> Self:
        return cls([team.id for team in debate.teams.values()], debate.revision)


@final
@dataclass(frozen=True, slots=True)
class DebateFields:
    debate: DebateDetails
    chosen: ChosenTeams
    options: Sequence[Team]

    @property
    def shown(self) -> ShownDebate:
        return ShownDebate(debate_id=self.debate.id, revision=self.chosen.revision)


@final
class DrawEditForm(BaseModel):
    """The debates that the page showed, and the teams chosen for one after another.

    Each debate has a team for each of its positions, in the order of the format's.
    """

    model_config = ConfigDict(extra="forbid")

    debates: list[Json[ShownDebate]]
    team_ids: list[PositiveInt64]

    def is_complete(self, teams_per_debate: int) -> bool:
        return len(self.team_ids) == len(self.debates) * teams_per_debate

    def list_repeated_teams(self) -> set[int]:
        places = collections.Counter(self.team_ids)
        return {team_id for team_id, count in places.items() if count > 1}

    def to_chosen(self, teams_per_debate: int) -> dict[int, ChosenTeams]:
        by_debate = itertools.batched(self.team_ids, teams_per_debate, strict=True)
        return {
            debate.debate_id: ChosenTeams(team_ids, debate.revision)
            for debate, team_ids in zip(self.debates, by_debate, strict=True)
        }


async def _get_drawn_round(round_: RoundDep) -> RoundDetails:
    if round_.kind != RoundKind.PRELIMINARY or not round_.progress.is_drawn:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)
    return round_


type DrawnRoundDep = Annotated[RoundDetails, Depends(_get_drawn_round)]


@edit_draw_router.get("")
async def edit_draw_page(
    request: Request,
    tournament: TournamentDep,
    round_: DrawnRoundDep,
    session: SessionDep,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="edit_draw.html",
        context=await _page_context(session, tournament, round_, {}, refusals=[]),
    )


@edit_draw_router.post("")
async def save_draw_edit(
    request: Request,
    tournament: TournamentDep,
    round_: DrawnRoundDep,
    form: Annotated[DrawEditForm, Form()],
    session: SessionDep,
) -> Response:
    teams_per_debate = len(tournament.format.rules.positions)
    if not form.is_complete(teams_per_debate):
        raise HTTPException(http.HTTPStatus.UNPROCESSABLE_CONTENT)

    chosen = form.to_chosen(teams_per_debate)
    if len(form.list_repeated_teams()) > 0:
        refusal = await _say_who_is_repeated(session, round_, form)
        status = http.HTTPStatus.UNPROCESSABLE_CONTENT
    else:
        debates = await list_debate_details_in_round(session, round_.id)
        try:
            edits = _to_edits(debates, chosen)
            await edit_draw(session, round_.id, edits)
        except (
            TabbitOtherDrawError,
            TabbitDebateChangedError,
            TabbitTeamsNotFoundError,
        ):
            chosen = {}
            refusal = (
                "The draw changed after you opened the page, and is like this now. "
                "Edit it again."
            )
        except (
            TabbitDebateHeldError,
            TabbitDebateHasFeedbackError,
            TabbitTeamWithdrewError,
            TabbitLaterRoundDrawnError,
            TabbitRoomShortageError,
        ) as exc:
            refusal = _say_why(exc)
        else:
            return RedirectResponse(
                request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
                status_code=http.HTTPStatus.SEE_OTHER,
            )
        status = http.HTTPStatus.CONFLICT

    return templates.TemplateResponse(
        request=request,
        name="edit_draw.html",
        context=await _page_context(session, tournament, round_, chosen, [refusal]),
        status_code=status,
    )


def _to_edits(
    debates: Sequence[DebateDetails],
    chosen: Mapping[int, ChosenTeams],
) -> dict[DebateId, Edit]:
    """Put the teams chosen for every debate in its positions.

    Raises:
        TabbitOtherDrawError: If they were chosen for another draw.
    """
    if {debate.id for debate in debates} != chosen.keys():
        raise TabbitOtherDrawError
    return {
        DebateId(debate.id): Edit(
            debate.debate.positions.with_teams(chosen[debate.id].team_ids),
            chosen[debate.id].revision,
        )
        for debate in debates
    }


async def _say_who_is_repeated(
    session: AsyncSession,
    round_: RoundDetails,
    form: DrawEditForm,
) -> str:
    availability = await list_team_availability(session, round_.id)
    repeated = form.list_repeated_teams()
    names = [entry.team.name for entry in availability if entry.team.id in repeated]
    return f"A team can only have one position. Check {', '.join(names)}."


def _say_why(
    refusal: TabbitDebateHeldError
    | TabbitDebateHasFeedbackError
    | TabbitTeamWithdrewError
    | TabbitLaterRoundDrawnError
    | TabbitRoomShortageError,
) -> str:
    """Say why the draw cannot have these teams."""
    match refusal:
        case TabbitDebateHeldError() | TabbitDebateHasFeedbackError():
            return "A debate that has a result or feedback keeps its teams."
        case TabbitTeamWithdrewError():
            return "A team withdrew after you opened the page. Choose another."
        case TabbitLaterRoundDrawnError():
            return "An elimination round has been drawn, so debates keep their teams."
        case TabbitRoomShortageError():
            return (
                f"Every debate needs a room, so {refusal.missing_rooms} more must be "
                "available first."
            )
        case _:  # pragma: no cover
            assert_never(refusal)


async def _page_context(
    session: AsyncSession,
    tournament: Tournament,
    round_: RoundDetails,
    chosen: Mapping[int, ChosenTeams],
    refusals: Sequence[str],
) -> dict[str, object]:
    debates = await list_debate_details_in_round(session, round_.id)
    availability = await list_team_availability(session, round_.id)
    with_feedback = await list_debates_with_feedback(session, round_.id)
    is_break_drawn = await is_any_round_drawn(
        session, tournament.id, RoundKind.ELIMINATION
    )
    drawn_ids = {team.id for debate in debates for team in debate.teams.values()}
    fields = [
        DebateFields(
            debate=debate,
            chosen=chosen.get(debate.id, ChosenTeams.as_drawn(debate)),
            options=_list_options(
                debate,
                availability,
                drawn_ids,
                keeps_teams=is_break_drawn or DebateId(debate.id) in with_feedback,
            ),
        )
        for debate in debates
    ]
    return {
        "tournament": tournament,
        "round": round_,
        "positions": tournament.format.rules.positions,
        "fields": fields,
        "can_draw_again": await _can_draw_again(session, round_.id),
        "refusals": refusals,
    }


async def _can_draw_again(session: AsyncSession, round_id: int) -> bool:
    try:
        await check_draw_deletion(session, round_id)
    except (
        TabbitRoundHasResultsError,
        TabbitRoundHasJudgesError,
        TabbitDrawnInAdvanceError,
        TabbitLaterRoundDrawnError,
    ):
        return False
    return True


def _list_options(
    debate: DebateDetails,
    availability: Sequence[TeamAvailability],
    drawn_ids: AbstractSet[int],
    *,
    keeps_teams: bool,
) -> list[Team]:
    """List the teams that a debate can have, which are its own once it was held.

    Only a forfeit can have a team that has withdrawn, and only one in the draw.
    """
    own_ids = {team.id for team in debate.teams.values()}
    if debate.status == DebateStatus.HELD or keeps_teams:
        return [entry.team for entry in availability if entry.team.id in own_ids]
    can_have_withdrawn = drawn_ids if debate.status == DebateStatus.FORFEITED else set()
    return [
        entry.team
        for entry in availability
        if not entry.has_withdrawn or entry.team.id in can_have_withdrawn
    ]
