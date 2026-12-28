import http
from typing import Annotated
from typing import Final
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
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.session import SessionDep
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.http.api.schemas.fields import NonNegativeInt64
from tabbit.http.views.dependencies import DebateDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.results.typed_results import redirect_to_round
from tabbit.http.views.templating import templates

delete_result_router: Final = APIRouter(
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


@delete_result_router.get("")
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


@delete_result_router.post("")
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
