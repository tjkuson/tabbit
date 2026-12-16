import http
import logging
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
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import draw
from tabbit.database.operations import motion as motion_crud
from tabbit.database.operations import round as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import Turnout
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.exceptions import TabbitLaterRoundDrawnError
from tabbit.exceptions import TabbitRoundDrawnError
from tabbit.exceptions import TabbitRoundHasBallotsError
from tabbit.exceptions import TabbitRoundSequenceTakenError
from tabbit.exceptions import TabbitRoundUnfinishedError
from tabbit.exceptions import TabbitTeamCountError
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import CurrentRoundDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)

rounds_router: Final = APIRouter(prefix="/tournaments/{slug}/rounds")


async def _get_round(rounds: RoundsDep, round_id: PositiveInt64) -> RoundDetails:
    for round_ in rounds:
        if round_.id == round_id:
            return round_

    raise HTTPException(http.HTTPStatus.NOT_FOUND)


type RoundDep = Annotated[RoundDetails, Depends(_get_round)]


@final
class RoundForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: PositiveInt64


@final
class DeleteDrawForm(BaseModel):
    """The debates in the draw that the user chose to delete."""

    model_config = ConfigDict(extra="forbid")

    debate_ids: list[PositiveInt64]


@rounds_router.post("")
async def add_round(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[RoundForm, Form()],
    session: SessionDep,
) -> Response:
    """Add a round. Sending the form twice adds only one."""
    round_ = RoundCreate(
        tournament_id=tournament.id,
        sequence=form.sequence,
        name=f"Round {form.sequence}",
    )
    try:
        await crud.create_round(session, round_)
    except TabbitRoundSequenceTakenError:
        logger.info(
            "Round already exists.",
            extra={"tournament_id": tournament.id, "sequence": form.sequence},
        )
    except TabbitLaterRoundDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.get("/{round_id:int}")
async def round_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    current: CurrentRoundDep,
    session: SessionDep,
) -> Response:
    """Show a round's debates and ballots, or what it needs before it is drawn."""
    team_count = await team_crud.count_teams(session, tournament.id)
    missing = []
    entered = []
    for details in await debate_crud.list_debate_details_in_round(session, round_.id):
        debate = details.debate
        match debate:
            case DecidedDebate():
                entered.append(details)
            case UndecidedDebate():
                missing.append(details)
            case _:  # pragma: no cover
                assert_never(debate)

    return templates.TemplateResponse(
        request=request,
        name="round.html",
        context={
            "tournament": tournament,
            "round": round_,
            "current": current,
            "turnout": Turnout(team_count),
            "motion_count": await motion_crud.count_motions(session, round_.id),
            "positions": list(DebatePosition),
            "missing": missing,
            "entered": entered,
        },
    )


@rounds_router.post("/{round_id:int}/draw")
async def draw_round(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    """Draw a round, then show its debates. Drawing it twice keeps the first draw."""
    try:
        await draw.create_draw(session, round_.id)
    except TabbitRoundDrawnError:
        logger.info("Round is already drawn.", extra={"round_id": round_.id})
    except (TabbitRoundUnfinishedError, TabbitTeamCountError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/draw/delete")
async def remove_draw(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    form: Annotated[DeleteDrawForm, Form()],
    session: SessionDep,
) -> Response:
    """Delete a round's draw, unless it has ballots or has been drawn again."""
    debates = await debate_crud.list_debate_details_in_round(session, round_.id)
    if form.debate_ids != [debate.id for debate in debates]:
        raise HTTPException(http.HTTPStatus.CONFLICT)

    try:
        await draw.delete_draw(session, round_.id)
    except TabbitRoundHasBallotsError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@rounds_router.post("/{round_id:int}/delete")
async def remove_round(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    session: SessionDep,
) -> Response:
    """Delete a round that has not been drawn."""
    try:
        await crud.delete_round(session, round_.id)
    except TabbitRoundDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tournament_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
