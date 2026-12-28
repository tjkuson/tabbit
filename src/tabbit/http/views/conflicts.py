import http
import logging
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

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import conflict_kind as crud
from tabbit.database.operations import tournament as tournament_crud
from tabbit.database.operations.conflict import TabbitConflictAlreadyRecordedError
from tabbit.database.operations.conflict_kind import TabbitConflictKindInUseError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNameTakenError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas.conflict import ConflictParties
from tabbit.database.schemas.conflict import RecordedConflictCreate
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.conflict_kind import ConflictKindCreate
from tabbit.database.schemas.conflict_kind import ConflictKindPatch
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.database.session import SessionDep
from tabbit.debating.judges import ConflictLevel
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import ConflictKindsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)

conflicts_router: Final = APIRouter(prefix="/tournaments/{slug}/conflicts")


async def _get_conflict_kind(
    kinds: ConflictKindsDep,
    kind_id: PositiveInt64,
) -> ConflictKind:
    for kind in kinds:
        if kind.id == kind_id:
            return kind

    raise HTTPException(http.HTTPStatus.NOT_FOUND)


type ConflictKindDep = Annotated[ConflictKind, Depends(_get_conflict_kind)]


@final
class SameInstitutionForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: SameInstitutionRule


@final
class PanelInstitutionForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: PanelInstitutionRule


@final
class ConflictKindForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    level: ConflictLevel


@conflicts_router.get("")
async def conflicts_page(
    request: Request,
    tournament: TournamentDep,
    kinds: ConflictKindsDep,
    session: SessionDep,
) -> Response:
    context = await _conflicts_context(session, tournament, kinds)
    return templates.TemplateResponse(
        request=request,
        name="conflicts.html",
        context={**context, "refused": None},
    )


@conflicts_router.post("/same-institution")
async def change_same_institution_rule(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[SameInstitutionForm, Form()],
    session: SessionDep,
) -> Response:
    await tournament_crud.patch_tournament(
        session,
        tournament.id,
        TournamentPatch(same_institution_rule=form.rule),
    )
    return RedirectResponse(
        request.url_for("conflicts_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@conflicts_router.post("/panel-institution")
async def change_panel_institution_rule(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[PanelInstitutionForm, Form()],
    session: SessionDep,
) -> Response:
    await tournament_crud.patch_tournament(
        session,
        tournament.id,
        TournamentPatch(panel_institution_rule=form.rule),
    )
    return RedirectResponse(
        request.url_for("conflicts_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@conflicts_router.post("/kinds")
async def add_conflict_kind(
    request: Request,
    tournament: TournamentDep,
    kinds: ConflictKindsDep,
    form: Annotated[ConflictKindForm, Form()],
    session: SessionDep,
) -> Response:
    kind_create = ConflictKindCreate(
        tournament_id=tournament.id,
        name=form.name,
        level=form.level,
    )
    try:
        await crud.create_conflict_kind(session, kind_create)
    except TabbitConflictKindNameTakenError:
        context = await _conflicts_context(session, tournament, kinds)
        return templates.TemplateResponse(
            request=request,
            name="conflicts.html",
            context={**context, "refused": form},
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("conflicts_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@conflicts_router.post("/kinds/{kind_id:int}")
async def change_conflict_kind(
    request: Request,
    tournament: TournamentDep,
    kinds: ConflictKindsDep,
    kind: ConflictKindDep,
    form: Annotated[ConflictKindForm, Form()],
    session: SessionDep,
) -> Response:
    kind_patch = ConflictKindPatch(name=form.name, level=form.level)
    try:
        await crud.patch_conflict_kind(session, kind.id, kind_patch)
    except TabbitConflictKindNameTakenError:
        context = await _conflicts_context(session, tournament, kinds)
        return templates.TemplateResponse(
            request=request,
            name="conflicts.html",
            context={**context, "refused": form},
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("conflicts_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@conflicts_router.post("/kinds/{kind_id:int}/delete")
async def remove_conflict_kind(
    request: Request,
    tournament: TournamentDep,
    kind: ConflictKindDep,
    session: SessionDep,
) -> Response:
    try:
        await crud.delete_conflict_kind(session, kind.id)
    except TabbitConflictKindInUseError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("conflicts_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _conflicts_context(
    session: AsyncSession,
    tournament: Tournament,
    kinds: list[ConflictKind],
) -> dict[str, object]:
    used_ids = await crud.list_used_conflict_kind_ids(session, tournament.id)
    return {
        "tournament": tournament,
        "rules": list(SameInstitutionRule),
        "panel_rules": list(PanelInstitutionRule),
        "kinds": kinds,
        "used_ids": used_ids,
        "levels": list(ConflictLevel),
    }


async def record_conflict(
    session: AsyncSession,
    kind_id: int,
    between: ConflictParties,
) -> None:
    """Record a conflict from a page. It does not matter if it was recorded before."""
    conflict_create = RecordedConflictCreate(kind_id=kind_id, between=between)
    try:
        await conflict_crud.record_conflict(session, conflict_create)
    except TabbitConflictAlreadyRecordedError:
        logger.info("The conflict is already recorded.", extra={"kind_id": kind_id})
    except (
        TabbitJudgesNotFoundError,
        TabbitSpeakersNotFoundError,
        TabbitInstitutionNotFoundError,
        TabbitConflictKindNotFoundError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
