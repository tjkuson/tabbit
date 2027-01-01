import http
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import Self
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
from pydantic import model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations import conflict as conflict_crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import speaker as speaker_crud
from tabbit.database.operations import team as crud
from tabbit.database.operations import withdrawal as withdrawal_crud
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.institution import TabbitInstitutionNotFoundError
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.speaker import TabbitSpeakerHasSpokenError
from tabbit.database.operations.team import TabbitTeamInBreakError
from tabbit.database.operations.team import TabbitTeamInDrawError
from tabbit.database.operations.team import TabbitTeamNameTakenError
from tabbit.database.operations.withdrawal import TabbitDebateCannotBeMissedError
from tabbit.database.schemas.conflict import ListRecordedConflictsQuery
from tabbit.database.schemas.conflict import SpeakerAndInstitution
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.institution import Institution
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.speaker import SpeakerCreate
from tabbit.database.schemas.speaker import SpeakerPatch
from tabbit.database.schemas.team import TeamCreate
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.team import TeamPatch
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.format_rules import TabbitNoSeededRoundsError
from tabbit.debating.formats import AnyPosition
from tabbit.debating.rooms import TabbitRoomShortageError
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitEliminationRoundError
from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import TeamKind
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.conflicts import record_conflict
from tabbit.http.views.dependencies import ConflictKindsDep
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_results
from tabbit.http.views.forms import InstitutionChoice
from tabbit.http.views.templating import templates

teams_router: Final = APIRouter(prefix="/tournaments/{slug}/teams")


async def _get_team(
    tournament: TournamentDep,
    team_id: PositiveInt64,
    session: SessionDep,
) -> TeamDetails:
    team = await crud.get_team_details(session, team_id)
    if team is None or team.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return team


type TeamDep = Annotated[TeamDetails, Depends(_get_team)]


async def _get_speaker(team: TeamDep, speaker_id: PositiveInt64) -> Speaker:
    for speaker in team.speakers:
        if speaker.id == speaker_id:
            return speaker

    raise HTTPException(http.HTTPStatus.NOT_FOUND)


type SpeakerDep = Annotated[Speaker, Depends(_get_speaker)]


@final
@dataclass(frozen=True, slots=True)
class ShownDebate:
    round: Round
    position: AnyPosition
    result: str


@final
class TeamForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    speaker_names: list[NonBlankStr]
    institution_ids: list[InstitutionChoice]

    @model_validator(mode="after")
    def check_speakers(self) -> Self:
        if len(self.speaker_names) != len(self.institution_ids):
            raise ValueError("Every speaker needs a choice of institution.")
        return self


@final
class TeamNameForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr


@final
class TeamKindForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: TeamKind


@final
class WithdrawalForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_id: PositiveInt64


@final
class SeedingGroupForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seeding_group: SeedingGroup


@final
class SpeakerForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    institution_id: InstitutionChoice


@final
class SpeakerInstitutionConflictForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: PositiveInt64
    kind_id: PositiveInt64


@teams_router.get("")
async def teams_page(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    session: SessionDep,
) -> Response:
    teams = await crud.list_team_details(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="teams.html",
        context={
            "tournament": tournament,
            "teams": teams,
            "institutions": institutions,
            "refused": None,
        },
    )


@teams_router.post("")
async def add_team(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    form: Annotated[TeamForm, Form()],
    session: SessionDep,
) -> Response:
    if len(form.speaker_names) != tournament.format.rules.speakers_per_team:
        raise HTTPException(http.HTTPStatus.UNPROCESSABLE_CONTENT)

    try:
        team = await crud.create_team(
            session,
            TeamCreate(
                tournament_id=tournament.id,
                name=form.name,
                abbreviation=None,
                kind=TeamKind.COMPETING,
                seeding_group=SeedingGroup.UNSEEDED,
            ),
        )
    except TabbitTeamNameTakenError:
        teams = await crud.list_team_details(session, tournament.id)
        return templates.TemplateResponse(
            request=request,
            name="teams.html",
            context={
                "tournament": tournament,
                "teams": teams,
                "institutions": institutions,
                "refused": form,
            },
            status_code=http.HTTPStatus.CONFLICT,
        )

    speakers = zip(form.speaker_names, form.institution_ids, strict=True)
    try:
        for name, institution_id in speakers:
            speaker_create = SpeakerCreate(
                team_id=team.id,
                institution_id=institution_id,
                name=name,
            )
            await speaker_crud.create_speaker(session, speaker_create)
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("teams_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.get("/{team_id:int}")
async def team_page(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    session: SessionDep,
) -> Response:
    context = await _team_context(session, tournament, team, institutions, kinds)
    return templates.TemplateResponse(
        request=request,
        name="team.html",
        context=context,
    )


@teams_router.post("/{team_id:int}")
async def rename_team(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    form: Annotated[TeamNameForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await crud.patch_team(session, team.id, TeamPatch(name=form.name))
    except TabbitTeamNameTakenError:
        context = await _team_context(session, tournament, team, institutions, kinds)
        return templates.TemplateResponse(
            request=request,
            name="team.html",
            context={**context, "refused": form},
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/kind")
async def change_team_kind(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    form: Annotated[TeamKindForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await crud.patch_team(session, team.id, TeamPatch(kind=form.kind))
    except TabbitTeamInBreakError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/seeding-group")
async def change_seeding_group(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    form: Annotated[SeedingGroupForm, Form()],
    session: SessionDep,
) -> Response:
    team_patch = TeamPatch(seeding_group=form.seeding_group)
    try:
        await crud.patch_team(session, team.id, team_patch)
    except TabbitNoSeededRoundsError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/withdrawal")
async def withdraw_team(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    form: Annotated[WithdrawalForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await withdrawal_crud.withdraw_team(session, team.id, form.round_id)
    except (
        TabbitRoundNotFoundError,
        TabbitEliminationRoundError,
        TabbitLaterRoundDrawnError,
        TabbitDebateCannotBeMissedError,
    ) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitRoomShortageError as exc:
        context = await _team_context(session, tournament, team, institutions, kinds)
        return templates.TemplateResponse(
            request=request,
            name="team.html",
            context={**context, "missing_rooms": exc.missing_rooms},
            status_code=http.HTTPStatus.CONFLICT,
        )

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/withdrawal/delete")
async def put_team_back(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    institutions: InstitutionsDep,
    kinds: ConflictKindsDep,
    session: SessionDep,
) -> Response:
    try:
        await withdrawal_crud.delete_withdrawal(session, team.id)
    except TabbitLaterRoundDrawnError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc
    except TabbitRoomShortageError as exc:
        context = await _team_context(session, tournament, team, institutions, kinds)
        return templates.TemplateResponse(
            request=request,
            name="team.html",
            context={**context, "missing_rooms": exc.missing_rooms},
            status_code=http.HTTPStatus.CONFLICT,
        )
    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/delete")
async def remove_team(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    session: SessionDep,
) -> Response:
    try:
        await crud.delete_team(session, team.id)
    except (TabbitTeamInDrawError, TabbitTeamInBreakError) as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("teams_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/speakers")
async def add_speaker(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    form: Annotated[SpeakerForm, Form()],
    session: SessionDep,
) -> Response:
    speaker_create = SpeakerCreate(
        team_id=team.id,
        institution_id=form.institution_id,
        name=form.name,
    )
    try:
        await speaker_crud.create_speaker(session, speaker_create)
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=team.id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/speakers/{speaker_id:int}")
async def change_speaker(
    request: Request,
    tournament: TournamentDep,
    speaker: SpeakerDep,
    form: Annotated[SpeakerForm, Form()],
    session: SessionDep,
) -> Response:
    speaker_patch = SpeakerPatch(institution_id=form.institution_id, name=form.name)
    try:
        await speaker_crud.patch_speaker(session, speaker.id, speaker_patch)
    except TabbitInstitutionNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=speaker.team_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/speakers/{speaker_id:int}/delete")
async def remove_speaker(
    request: Request,
    tournament: TournamentDep,
    speaker: SpeakerDep,
    session: SessionDep,
) -> Response:
    try:
        await speaker_crud.delete_speaker(session, speaker.id)
    except TabbitSpeakerHasSpokenError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=speaker.team_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post("/{team_id:int}/speakers/{speaker_id:int}/institution-conflicts")
async def record_speaker_institution_conflict(
    request: Request,
    tournament: TournamentDep,
    speaker: SpeakerDep,
    form: Annotated[SpeakerInstitutionConflictForm, Form()],
    session: SessionDep,
) -> Response:
    between = SpeakerAndInstitution(speaker.id, form.institution_id)
    await record_conflict(session, form.kind_id, between)
    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=speaker.team_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@teams_router.post(
    "/{team_id:int}/speakers/{speaker_id:int}/conflicts/{conflict_id:int}/delete",
)
async def remove_conflict_of_speaker(
    request: Request,
    tournament: TournamentDep,
    speaker: SpeakerDep,
    conflict_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    query = ListRecordedConflictsQuery(tournament.id, speaker_id=speaker.id)
    conflicts = await conflict_crud.list_recorded_conflicts(session, query)
    if conflict_id not in {conflict.id for conflict in conflicts}:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    await conflict_crud.remove_conflict(session, conflict_id)
    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=speaker.team_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _team_context(
    session: AsyncSession,
    tournament: Tournament,
    team: TeamDetails,
    institutions: list[Institution],
    kinds: list[ConflictKind],
) -> dict[str, object]:
    institution_conflicts = {}
    for speaker in team.speakers:
        conflicts = await conflict_crud.list_speaker_institution_conflicts(
            session,
            speaker.id,
        )
        institution_conflicts[speaker.id] = conflicts

    details_of_debates = await debate_crud.list_debate_details_with_team(
        session, team.id
    )
    breaks_in = await breaks_crud.list_categories_team_breaks_in(session, team.id)
    is_in_break = await crud.is_in_break(session, team.id)
    ids_in_results = await speaker_crud.list_speakers_in_results(session, team.id)
    return {
        "tournament": tournament,
        "team": team,
        "institutions": institutions,
        "kinds": kinds,
        "institution_conflicts": institution_conflicts,
        "breaks_in": breaks_in,
        "is_in_break": is_in_break,
        "kinds_of_team": [*TeamKind],
        "seeding_groups": [*SeedingGroup],
        "debates": [
            ShownDebate(
                round=details.round,
                position=position,
                result=describe_results(details.debate).get(team.id, "no result yet"),
            )
            for details in details_of_debates
            for position, drawn_team in details.teams.items()
            if drawn_team.id == team.id
        ],
        "ids_in_results": ids_in_results,
        "refused": None,
        "missing_rooms": 0,
        "withdrawal": await withdrawal_crud.get_withdrawal(session, team.id),
        "rounds_to_miss": await withdrawal_crud.list_rounds_team_can_miss(
            session,
            team.id,
        ),
        "is_elimination_round_drawn": await is_any_round_drawn(
            session,
            tournament.id,
            RoundKind.ELIMINATION,
        ),
    }
