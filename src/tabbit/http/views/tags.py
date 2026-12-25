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

from tabbit.database.operations import break_category as break_category_crud
from tabbit.database.operations import tag as crud
from tabbit.database.operations import team as team_crud
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.operations.tag import TabbitTagInUseError
from tabbit.database.operations.tag import TabbitTagNameTakenError
from tabbit.database.schemas.tag import Tag
from tabbit.database.schemas.tag import TagCreate
from tabbit.database.session import SessionDep
from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import EveryTeam
from tabbit.debating.breaks import TagRule
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)

tags_router: Final = APIRouter(prefix="/tournaments/{slug}/tags")


@final
class TagForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr


@final
class TaggedSpeakerForm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: PositiveInt64


async def _get_tag(
    tournament: TournamentDep,
    tag_id: PositiveInt64,
    session: SessionDep,
) -> Tag:
    tag = await crud.get_tag(session, tag_id)
    if tag is None or tag.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return tag


type TagDep = Annotated[Tag, Depends(_get_tag)]


@tags_router.get("")
async def tags_page(
    request: Request,
    tournament: TournamentDep,
    session: SessionDep,
) -> Response:
    tags = await crud.list_tags_in_tournament(session, tournament.id)
    teams = await team_crud.list_team_details(session, tournament.id)
    categories = await break_category_crud.list_break_categories_in_tournament(
        session,
        tournament.id,
    )
    speakers_with = {}
    for tag in tags:
        speakers_with[tag.id] = await crud.list_speakers_for_tag(session, tag.id)
    return templates.TemplateResponse(
        request=request,
        name="tags.html",
        context={
            "tournament": tournament,
            "tags": tags,
            "teams": teams,
            "team_names": {team.id: team.name for team in teams},
            "speakers_with": speakers_with,
            "categories_counting": {
                tag.id: [
                    category
                    for category in categories
                    if _counts_tag(category.eligibility, tag)
                ]
                for tag in tags
            },
        },
    )


def _counts_tag(eligibility: Eligibility, tag: Tag) -> bool:
    match eligibility:
        case EveryTeam():
            return False
        case TagRule():
            return tag.id in eligibility.tag_ids
        case _:  # pragma: no cover
            assert_never(eligibility)


@tags_router.post("")
async def add_tag(
    request: Request,
    tournament: TournamentDep,
    form: Annotated[TagForm, Form()],
    session: SessionDep,
) -> Response:
    tag_create = TagCreate(tournament_id=tournament.id, name=form.name)
    try:
        await crud.create_tag(session, tag_create)
    except TabbitTagNameTakenError:
        logger.info(
            "The tag already exists.",
            extra={"tournament_id": tournament.id, "tag_name": form.name},
        )

    return RedirectResponse(
        request.url_for("tags_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@tags_router.post("/{tag_id:int}/delete")
async def remove_tag(
    request: Request,
    tournament: TournamentDep,
    tag: TagDep,
    session: SessionDep,
) -> Response:
    try:
        await crud.delete_tag(session, tag.id)
    except TabbitTagInUseError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tags_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@tags_router.post("/{tag_id:int}/speakers")
async def give_tag(
    request: Request,
    tournament: TournamentDep,
    tag: TagDep,
    form: Annotated[TaggedSpeakerForm, Form()],
    session: SessionDep,
) -> Response:
    try:
        await crud.add_speakers_to_tag(session, tag.id, {form.speaker_id})
    except TabbitSpeakersNotFoundError as exc:
        raise HTTPException(http.HTTPStatus.CONFLICT) from exc

    return RedirectResponse(
        request.url_for("tags_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )


@tags_router.post("/{tag_id:int}/speakers/{speaker_id:int}/delete")
async def take_tag(
    request: Request,
    tournament: TournamentDep,
    tag: TagDep,
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> Response:
    await crud.remove_speaker_from_tag(session, tag.id, speaker_id)
    return RedirectResponse(
        request.url_for("tags_page", slug=tournament.slug),
        status_code=http.HTTPStatus.SEE_OTHER,
    )
