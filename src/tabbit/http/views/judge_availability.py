import http
from collections.abc import Mapping
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import Form
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
from fastapi.responses import RedirectResponse

from tabbit.database.operations import judge_availability
from tabbit.database.schemas.judge import Judge
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitRoundFinishedError
from tabbit.http.views.availability import AvailabilityForm
from tabbit.http.views.availability import Choice
from tabbit.http.views.availability import Ticks
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import RoundDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

judge_availability_router: Final = APIRouter(
    prefix="/tournaments/{slug}/rounds/{round_id:int}/judges",
)


@judge_availability_router.get("")
async def judge_availability_page(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    institutions: InstitutionsDep,
    session: SessionDep,
    tick: Ticks = Ticks.SAVED,
) -> Response:
    """Show who can judge in a round. Ticking judges saves nothing by itself."""
    judges = await judge_availability.list_judge_availability(session, round_.id)
    available_ids = [entry.judge.id for entry in judges if entry.is_available]
    names = {institution.id: institution.name for institution in institutions}
    return templates.TemplateResponse(
        request=request,
        name="judge_availability.html",
        context={
            "tournament": tournament,
            "round": round_,
            "judges": [
                Choice(id=entry.judge.id, label=_describe(entry.judge, names))
                for entry in judges
            ],
            "available_ids": available_ids,
            "ticked": tick.choose([entry.judge.id for entry in judges], available_ids),
        },
    )


@judge_availability_router.post("")
async def save_judge_availability(
    request: Request,
    tournament: TournamentDep,
    round_: RoundDep,
    rounds: RoundsDep,
    form: Annotated[AvailabilityForm, Form()],
    session: SessionDep,
) -> Response:
    """Save who can judge in a round, or in every later round too."""
    try:
        await judge_availability.change_judge_availability(
            session,
            form.round_ids(round_, rounds),
            form.changes(),
        )
    except TabbitRoundFinishedError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("round_page", slug=tournament.slug, round_id=round_.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


def _describe(judge: Judge, institution_names: Mapping[int, str]) -> str:
    """Say where a judge is from, to tell apart two judges with the same name."""
    if judge.institution_id is None:
        return judge.name
    else:
        return f"{judge.name} ({institution_names[judge.institution_id]})"
