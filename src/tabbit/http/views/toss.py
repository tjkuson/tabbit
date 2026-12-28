import http
from collections.abc import Sequence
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

from tabbit.database.operations import toss as crud
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.debates import AnyPosition
from tabbit.debating.positions import TabbitTeamNotInDebateError
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

toss_router: Final = APIRouter(prefix="/tournaments/{slug}/debates/{debate_id:int}")


@final
class TossForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_team_id: PositiveInt64
    revision: NonNegativeInt64


async def _get_debate_with_toss(
    tournament: TournamentDep,
    details: DebateDep,
) -> DebateDetails:
    if not tournament.format.rules.has_toss(details.round.kind):
        raise HTTPException(http.HTTPStatus.NOT_FOUND)
    return details


type DebateWithTossDep = Annotated[DebateDetails, Depends(_get_debate_with_toss)]


@toss_router.get("/toss")
async def toss_page(
    request: Request,
    tournament: TournamentDep,
    debate: DebateWithTossDep,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="toss.html",
        context=_page_context(tournament, debate, refusals=[]),
    )


@toss_router.post("/toss")
async def save_toss(
    request: Request,
    tournament: TournamentDep,
    debate: DebateWithTossDep,
    form: Annotated[TossForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await crud.record_toss(
            session,
            debate,
            form.first_team_id,
            revision=form.revision,
        )
    except TabbitTeamNotInDebateError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitDebateChangedError:
        if _first_side(tournament) in debate.teams:
            now = "has this toss now. If it is wrong, save the right one."
        else:
            now = "has no toss. If it needs one, save it again."
        refusal = f"This debate changed after you opened the page, and {now}"
        return templates.TemplateResponse(
            request=request,
            name="toss.html",
            context=_page_context(tournament, debate, refusals=[refusal]),
            status_code=http.HTTPStatus.CONFLICT,
        )
    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=debate.round.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


def _first_side(tournament: Tournament) -> AnyPosition:
    return next(iter(tournament.format.rules.positions))


def _page_context(
    tournament: Tournament,
    debate: DebateDetails,
    refusals: Sequence[str],
) -> dict[str, object]:
    return {
        "tournament": tournament,
        "debate": debate,
        "first_side": _first_side(tournament),
        "refusals": refusals,
    }
