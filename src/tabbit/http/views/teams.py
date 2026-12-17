import http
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
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import speaker as speaker_crud
from tabbit.database.operations import team as crud
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.speaker import SpeakerCreate
from tabbit.database.schemas.speaker import SpeakerPatch
from tabbit.database.schemas.team import TeamCreate
from tabbit.database.schemas.team import TeamDetails
from tabbit.database.schemas.team import TeamPatch
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import UndecidedDebate
from tabbit.exceptions import TabbitTeamNameTakenError
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import InstitutionsDep
from tabbit.http.views.dependencies import TournamentDep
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
class TeamForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    first_speaker: NonBlankStr
    first_institution_id: InstitutionChoice
    second_speaker: NonBlankStr
    second_institution_id: InstitutionChoice


@final
class TeamNameForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr


@final
class SpeakerForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr
    institution_id: InstitutionChoice


@teams_router.get("")
async def teams_page(
    request: Request,
    tournament: TournamentDep,
    institutions: InstitutionsDep,
    session: SessionDep,
) -> Response:
    """Show every team in a tournament, and a form to add one."""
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
    """Add a team with two speakers, unless its name is taken."""
    try:
        team = await crud.create_team(
            session,
            TeamCreate(
                tournament_id=tournament.id,
                name=form.name,
                abbreviation=None,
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

    speakers = [
        (form.first_speaker, form.first_institution_id),
        (form.second_speaker, form.second_institution_id),
    ]
    for name, institution_id in speakers:
        await speaker_crud.create_speaker(
            session,
            SpeakerCreate(team_id=team.id, institution_id=institution_id, name=name),
        )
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
    session: SessionDep,
) -> Response:
    """Show a team's speakers and debates, with forms to change them."""
    context = await _team_context(session, tournament, team)
    return templates.TemplateResponse(
        request=request,
        name="team.html",
        context={**context, "institutions": institutions, "refused": None},
    )


@teams_router.post("/{team_id:int}")
async def rename_team(
    request: Request,
    tournament: TournamentDep,
    team: TeamDep,
    institutions: InstitutionsDep,
    form: Annotated[TeamNameForm, Form()],
    session: SessionDep,
) -> Response:
    """Rename a team, unless the new name is taken."""
    try:
        await crud.patch_team(session, team.id, TeamPatch(name=form.name))
    except TabbitTeamNameTakenError:
        context = await _team_context(session, tournament, team)
        return templates.TemplateResponse(
            request=request,
            name="team.html",
            context={**context, "institutions": institutions, "refused": form},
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
    """Delete a team that has not been drawn."""
    await crud.delete_team(session, team.id)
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
    """Add a speaker to a team."""
    await speaker_crud.create_speaker(
        session,
        SpeakerCreate(
            team_id=team.id,
            institution_id=form.institution_id,
            name=form.name,
        ),
    )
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
    """Change a speaker's name and institution."""
    await speaker_crud.patch_speaker(
        session,
        speaker.id,
        SpeakerPatch(institution_id=form.institution_id, name=form.name),
    )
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
    """Delete a speaker who has not spoken."""
    await speaker_crud.delete_speaker(session, speaker.id)
    return RedirectResponse(
        request.url_for("team_page", slug=tournament.slug, team_id=speaker.team_id),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


async def _team_context(
    session: AsyncSession,
    tournament: Tournament,
    team: TeamDetails,
) -> dict[str, object]:
    debates = await debate_crud.list_debate_details_with_team(session, team.id)
    missing = []
    entered = []
    spoken_ids = set()
    for details in debates:
        debate = details.debate
        positions = {team_id: position for position, team_id in debate.team_ids.items()}
        position = positions[team.id]
        match debate:
            case DecidedDebate(ballot=ballot):
                entered.append((details.round, position, ballot.results()[position]))
                first, second = ballot.speeches[position]
                spoken_ids |= {first.speaker_id, second.speaker_id}
            case UndecidedDebate():
                missing.append((details.round, position))
            case _:  # pragma: no cover
                assert_never(debate)

    return {
        "tournament": tournament,
        "team": team,
        "missing": missing,
        "entered": entered,
        "spoken_ids": spoken_ids,
    }
