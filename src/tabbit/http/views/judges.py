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
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import feedback as feedback_crud
from tabbit.database.operations import judge as crud
from tabbit.database.operations import judge_score as score_crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.conflict import TabbitSameJudgeError
from tabbit.database.operations.conflict_kind import TabbitConflictKindNotFoundError
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.judge import TabbitJudgeOnDebateError
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.schemas.judge import JudgeCreate
from tabbit.database.schemas.judge import JudgeDetails
from tabbit.database.schemas.judge import JudgePatch
from tabbit.database.schemas.judge import ScoreChange
from tabbit.database.session import SessionDep
from tabbit.debating.judges import JUDGE_SCORES
from tabbit.debating.judges import JudgeRole
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import JudgeScore
from tabbit.http.views.dependencies import ConflictKindsDep
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.feedback import show_feedback_from_judges
from tabbit.http.views.feedback import show_feedback_from_teams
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
    base_score: JudgeScore


@final
class ScoreChangeForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_id: PositiveInt64
    score: JudgeScore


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
    judges = await crud.list_judge_details(session, tournament.id)
    latest_scores = await score_crud.list_latest_scores(session, tournament.id)
    feedback_scores = await feedback_crud.list_feedback_scores(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="judges.html",
        context={
            "tournament": tournament,
            "judges": judges,
            "latest_scores": latest_scores,
            "feedback_scores": feedback_scores,
            "institutions": institutions,
            "roles": list(JudgeRole),
            "judge_scores": JUDGE_SCORES,
        },
    )


@judges_router.post("")
async def add_judge(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[JudgeForm, Form()],
    session: SessionDep,
) -> Response:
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
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    teams = await team_crud.list_team_details(session, tournament.id)
    judges = await crud.list_judges_in_tournament(session, tournament.id)
    other_judges = [other for other in judges if other.id != judge.id]
    latest_scores = await score_crud.list_latest_scores(session, tournament.id)
    score_changes = await score_crud.list_score_changes(session, judge.id)
    debates = await debate_crud.list_debate_details_with_judge(session, judge.id)
    from_teams = await feedback_crud.list_feedback_from_teams_on_judge(
        session,
        judge.id,
    )
    from_judges = await feedback_crud.list_feedback_from_judges_on_judge(
        session,
        judge.id,
    )
    given = await feedback_crud.list_feedback_given_by_judge(session, judge.id)
    return templates.TemplateResponse(
        request=request,
        name="judge.html",
        context={
            "tournament": tournament,
            "judge": judge,
            "score": latest_scores[judge.id],
            "rounds": {round_.id: round_ for round_ in rounds},
            "score_changes": score_changes,
            "from_teams": show_feedback_from_teams(from_teams, debates, judges),
            "from_judges": show_feedback_from_judges(from_judges, debates, judges),
            "given": show_feedback_from_judges(given, debates, judges),
            "rounds_judged": [details.round for details in debates],
            "teams": teams,
            "other_judges": other_judges,
            "institutions": institutions,
            "kinds": kinds,
            "roles": list(JudgeRole),
            "judge_scores": JUDGE_SCORES,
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


@judges_router.post("/{judge_id:int}/score-changes")
async def change_score(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    form: Annotated[ScoreChangeForm, Form()],
    session: SessionDep,
) -> Response:
    change = ScoreChange(round_id=form.round_id, score=form.score)
    try:
        await score_crud.change_score_after_round(session, judge.id, change)
    except TabbitRoundNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("judge_page", slug=tournament.slug, judge_id=judge.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@judges_router.post("/{judge_id:int}/score-changes/{round_id:int}/delete")
async def remove_score_change(
    request: Request,
    tournament: TournamentDep,
    judge: JudgeDep,
    round_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    await score_crud.delete_score_change(session, judge.id, round_id)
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
    """Removing a conflict twice does no harm."""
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
    """Removing a conflict twice does no harm."""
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
    """Removing a conflict twice does no harm."""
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
