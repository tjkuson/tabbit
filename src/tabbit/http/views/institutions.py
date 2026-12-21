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
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from pydantic import ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import institution as crud
from tabbit.database.operations.institution import TabbitInstitutionInUseError
from tabbit.database.operations.institution import TabbitInstitutionNameTakenError
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.institution import InstitutionPatch
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

institutions_router: Final = APIRouter(prefix="/tournaments/{slug}/institutions")


async def _get_institution(
    tournament: TournamentDep,
    institution_id: PositiveInt64,
    session: SessionDep,
) -> Institution:
    institution = await crud.get_institution(session, institution_id)
    if institution is None or institution.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return institution


type InstitutionDep = Annotated[Institution, Depends(_get_institution)]


@final
class InstitutionsForm(BaseModel):
    """The names of the institutions to add, with one on each line."""

    model_config = ConfigDict(extra="forbid")

    names: NonBlankStr


@final
class InstitutionForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr


@institutions_router.get("")
async def institutions_page(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    session: SessionDep,
) -> Response:
    """Show every institution in a tournament, with forms to add and change them."""
    context = await _institutions_context(session, tournament, institutions)
    return templates.TemplateResponse(
        request=request,
        name="institutions.html",
        context={**context, "refused": None},
    )


@institutions_router.post("")
async def add_institutions(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[InstitutionsForm, Form()],
    session: SessionDep,
) -> Response:
    """Add the institutions that are not there yet, however often each is listed."""
    lines = [line.strip() for line in form.names.splitlines()]
    names = [line for line in lines if line != ""]
    await crud.add_institutions(session, tournament.id, names)
    return RedirectResponse(
        request.url_for("institutions_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@institutions_router.post("/{institution_id:int}")
async def rename_institution(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    institution: InstitutionDep,
    form: Annotated[InstitutionForm, Form()],
    session: SessionDep,
) -> Response:
    """Rename an institution, unless the new name is taken."""
    try:
        await crud.patch_institution(
            session,
            institution.id,
            InstitutionPatch(name=form.name),
        )
    except TabbitInstitutionNameTakenError:
        context = await _institutions_context(session, tournament, institutions)
        return templates.TemplateResponse(
            request=request,
            name="institutions.html",
            context={**context, "refused": form},
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("institutions_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@institutions_router.post("/{institution_id:int}/delete")
async def remove_institution(
    request: Request,
    tournament: TournamentDep,
    institution: InstitutionDep,
    session: SessionDep,
) -> Response:
    """Delete an institution that no speaker or judge has a link to."""
    try:
        await crud.delete_institution(session, institution.id)
    except TabbitInstitutionInUseError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("institutions_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _institutions_context(
    session: AsyncSession,
    tournament: Tournament,
    institutions: list[Institution],
) -> dict[str, object]:
    """Find what the page shows, apart from a new name that was refused."""
    used_ids = await crud.list_used_institution_ids(session, tournament.id)
    return {
        "tournament": tournament,
        "institutions": institutions,
        "used_ids": used_ids,
    }
