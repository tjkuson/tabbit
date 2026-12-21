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

from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import judge as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.conflict import TabbitSameJudgeError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.judge import TabbitJudgeOnDebateError
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas.judge import JudgeCreate
from tabbit.database.schemas.judge import JudgeDetails
from tabbit.database.schemas.judge import JudgePatch
from tabbit.database.session import SessionDep
from tabbit.debating.judges import ALLOWED_BASE_SCORES
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import BaseScore
from tabbit.http.views.dependencies import ConflictKindsDep
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.forms import InstitutionChoice
from tabbit.http.views.templating import templates

judges_router: Final = APIRouter(prefix="/tournaments/{slug}/judges")


async def _get_judge(
    tournament: TournamentDep,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> JudgeDetails:
    judge = await crud.get_judge_details(session, judge_id)
    if judge is None or judge.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return judge


type JudgeDep = Annotated[JudgeDetails, Depends(_get_judge)]


@final
class JudgeForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    institution_id: InstitutionChoice
    highest_role: JudgeRole
    base_score: BaseScore


@final
class JudgeInstitutionConflictForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: PositiveInt64
    kind_id: PositiveInt64


@final
class JudgeSpeakerConflictForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: PositiveInt64
    kind_id: PositiveInt64


@final
class JudgeJudgeConflictForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    other_judge_id: PositiveInt64
    kind_id: PositiveInt64


@judges_router.get("")
async def judges_page(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    session: SessionDep,
) -> Response:
    """Show every judge in a tournament, and a form to add one."""
    judges = await crud.list_judge_details(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="judges.html",
        context={
            "tournament": tournament,
            "judges": judges,
            "institutions": institutions,
            "roles": list(JudgeRole),
            "allowed_base_scores": ALLOWED_BASE_SCORES,
        },
    )


@judges_router.post("")
async def add_judge(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[JudgeForm, Form()],
    session: SessionDep,
) -> Response:
    """Add a judge."""
    judge_create = JudgeCreate(
        tournament_id=tournament.id,
        institution_id=form.institution_id,
        name=form.name,
        highest_role=form.highest_role,
        base_score=form.base_score,
    )
    try:
        await crud.create_judge(session, judge_create)
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judges_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.get("/{judge_id:int}")
async def judge_page(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    session: SessionDep,
) -> Response:
    """Show a judge's details and conflicts, with forms to change them."""
    teams = await team_crud.list_team_details(session, tournament.id)
    judges = await crud.list_judges_in_tournament(session, tournament.id)
    other_judges = [other for other in judges if other.id != judge.id]
    rounds_judged = await crud.list_rounds_judged(session, judge.id)
    return templates.TemplateResponse(
        request=request,
        name="judge.html",
        context={
            "tournament": tournament,
            "judge": judge,
            "rounds_judged": rounds_judged,
            "teams": teams,
            "other_judges": other_judges,
            "institutions": institutions,
            "kinds": kinds,
            "roles": list(JudgeRole),
            "allowed_base_scores": ALLOWED_BASE_SCORES,
        },
    )


@judges_router.post("/{judge_id:int}")
async def change_judge(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    form: Annotated[JudgeForm, Form()],
    session: SessionDep,
) -> Response:
    """Change a judge's details."""
    judge_patch = JudgePatch(
        institution_id=form.institution_id,
        name=form.name,
        highest_role=form.highest_role,
        base_score=form.base_score,
    )
    try:
        await crud.patch_judge(session, judge.id, judge_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post("/{judge_id:int}/delete")
async def remove_judge(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    session: SessionDep,
) -> Response:
    """Delete a judge who is not on any debate."""
    try:
        await crud.delete_judge(session, judge.id)
    except TabbitJudgeOnDebateError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judges_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post("/{judge_id:int}/institution-conflicts")
async def record_judge_institution_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    form: Annotated[JudgeInstitutionConflictForm, Form()],
    session: SessionDep,
) -> Response:
    """Record a judge's conflict with an institution."""
    try:
        await conflict_crud.record_judge_institution_conflict(
            session,
            judge.id,
            form.institution_id,
            form.kind_id,
        )
    except (TabbitInstitutionNotFoundError, TabbitConflictKindNotFoundError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post(
    "/{judge_id:int}/institution-conflicts/{institution_id:int}/{kind_id:int}/delete"
)
async def remove_judge_institution_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    institution_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    """Remove a conflict with an institution. Removing it twice does no harm."""
    await conflict_crud.remove_judge_institution_conflict(
        session,
        judge.id,
        institution_id,
        kind_id,
    )
    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post("/{judge_id:int}/speaker-conflicts")
async def record_judge_speaker_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    form: Annotated[JudgeSpeakerConflictForm, Form()],
    session: SessionDep,
) -> Response:
    """Record a judge's conflict with a speaker."""
    try:
        await conflict_crud.record_judge_speaker_conflict(
            session,
            judge.id,
            form.speaker_id,
            form.kind_id,
        )
    except (TabbitSpeakersNotFoundError, TabbitConflictKindNotFoundError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post(
    "/{judge_id:int}/speaker-conflicts/{speaker_id:int}/{kind_id:int}/delete"
)
async def remove_judge_speaker_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    speaker_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    """Remove a conflict with a speaker. Removing it twice does no harm."""
    await conflict_crud.remove_judge_speaker_conflict(
        session,
        judge.id,
        speaker_id,
        kind_id,
    )
    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post("/{judge_id:int}/judge-conflicts")
async def record_judge_judge_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    form: Annotated[JudgeJudgeConflictForm, Form()],
    session: SessionDep,
) -> Response:
    """Record a judge's conflict with another judge, which each of them then has."""
    try:
        await conflict_crud.record_judge_judge_conflict(
            session,
            judge.id,
            form.other_judge_id,
            form.kind_id,
        )
    except (
        TabbitSameJudgeError,
        TabbitJudgesNotFoundError,
        TabbitConflictKindNotFoundError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post(
    "/{judge_id:int}/judge-conflicts/{other_judge_id:int}/{kind_id:int}/delete"
)
async def remove_judge_judge_conflict(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    other_judge_id: PositiveInt64,
    kind_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    """Remove a conflict with another judge. Removing it twice does no harm."""
    await conflict_crud.remove_judge_judge_conflict(
        session,
        judge.id,
        other_judge_id,
        kind_id,
    )
    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
