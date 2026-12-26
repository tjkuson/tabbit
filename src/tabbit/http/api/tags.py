import http
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import tag as crud
from tabbit.database.operations.speaker import TabbitSpeakersNotFoundError
from tabbit.database.operations.tag import TabbitTagInUseError
from tabbit.database.operations.tag import TabbitTagNameTakenError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas import tag as db_schemas
from tabbit.database.session import SessionDep
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import NameTaken
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import SpeakersNotFound
from tabbit.http.api.problems import TagInUse
from tabbit.http.api.problems import TournamentNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import Judge
from tabbit.http.api.schemas.speaker import Speaker
from tabbit.http.api.schemas.tag import AddJudgesToTag
from tabbit.http.api.schemas.tag import AddSpeakersToTag
from tabbit.http.api.schemas.tag import ListTagsQuery
from tabbit.http.api.schemas.tag import Tag
from tabbit.http.api.schemas.tag import TagCreate
from tabbit.http.api.schemas.tag import TagPatch

tags_router: Final = APIRouter(
    prefix="/tags",
    tags=[Tags.TAG],
)


@tags_router.post(
    "",
    status_code=http.HTTPStatus.CREATED,
    responses=conflict_response(
        NameTaken,
        TournamentNotFound,
    ),
)
async def create_tag(
    request: Request,
    response: Response,
    tag: TagCreate,
    session: SessionDep,
) -> Tag:
    tag_create = db_schemas.TagCreate(
        tournament_id=tag.tournament_id,
        name=tag.name,
    )
    try:
        db_tag = await crud.create_tag(session, tag_create)
    except TabbitTagNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    except TabbitTournamentNotFoundError as exc:
        raise RefusalError(TournamentNotFound()) from exc
    response.headers["Location"] = str(request.url_for("get_tag", tag_id=db_tag.id))
    return Tag.model_validate(db_tag)


@tags_router.get(
    "/{tag_id}",
    responses=not_found_response("tag"),
)
async def get_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> Tag:
    db_tag = await crud.get_tag(session, tag_id)
    if db_tag is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    return Tag.model_validate(db_tag)


@tags_router.delete(
    "/{tag_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tag") | conflict_response(TagInUse),
)
async def delete_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete a tag, which takes it off every speaker and judge."""
    try:
        deleted_id = await crud.delete_tag(session, tag_id)
    except TabbitTagInUseError as exc:
        raise RefusalError(TagInUse()) from exc
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")


@tags_router.patch(
    "/{tag_id}",
    responses=not_found_response("tag")
    | conflict_response(
        NameTaken,
    ),
)
async def patch_tag(
    tag_id: PositiveInt64,
    tag_patch: TagPatch,
    session: SessionDep,
) -> Tag:
    patch_data = tag_patch.model_dump()
    db_patch = db_schemas.TagPatch(**patch_data)
    try:
        db_tag = await crud.patch_tag(session, tag_id, db_patch)
    except TabbitTagNameTakenError as exc:
        raise RefusalError(NameTaken()) from exc
    if db_tag is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    return Tag.model_validate(db_tag)


@tags_router.get("")
async def list_tags(
    query: Annotated[ListTagsQuery, Query()],
    session: SessionDep,
) -> list[Tag]:
    db_query = db_schemas.ListTagsQuery(**query.model_dump())
    db_tags = await crud.list_tags(session, db_query)
    return [Tag.model_validate(db_tag) for db_tag in db_tags]


@tags_router.post(
    "/{tag_id}/speakers",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=conflict_response(
        SpeakersNotFound,
    )
    | not_found_response("tag"),
)
async def add_speakers_to_tag(
    tag_id: PositiveInt64,
    add_speakers: AddSpeakersToTag,
    session: SessionDep,
) -> None:
    """Add speakers to a tag. One who already has the tag keeps it."""
    try:
        result = await crud.add_speakers_to_tag(
            session,
            tag_id,
            add_speakers.speaker_ids,
        )
    except TabbitSpeakersNotFoundError as exc:
        refusal = SpeakersNotFound(speaker_ids=sorted(exc.speaker_ids))
        raise RefusalError(refusal) from exc
    if result is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")


@tags_router.delete(
    "/{tag_id}/speakers/{speaker_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("speaker-tag association"),
)
async def remove_speaker_from_tag(
    tag_id: PositiveInt64,
    speaker_id: PositiveInt64,
    session: SessionDep,
) -> None:
    result = await crud.remove_speaker_from_tag(session, tag_id, speaker_id)
    if result is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "The speaker did not have the tag.",
        )


@tags_router.get(
    "/{tag_id}/speakers",
    responses=not_found_response("tag"),
)
async def list_speakers_for_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> list[Speaker]:
    if await crud.get_tag(session, tag_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    db_speakers = await crud.list_speakers_for_tag(session, tag_id)
    return [Speaker.model_validate(db_speaker) for db_speaker in db_speakers]


@tags_router.post(
    "/{tag_id}/judges",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=conflict_response(
        JudgesNotFound,
    )
    | not_found_response("tag"),
)
async def add_judges_to_tag(
    tag_id: PositiveInt64,
    add_judges: AddJudgesToTag,
    session: SessionDep,
) -> None:
    """Add judges to a tag. One who already has the tag keeps it."""
    try:
        result = await crud.add_judges_to_tag(session, tag_id, add_judges.judge_ids)
    except TabbitJudgesNotFoundError as exc:
        refusal = JudgesNotFound(judge_ids=sorted(exc.judge_ids))
        raise RefusalError(refusal) from exc
    if result is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")


@tags_router.delete(
    "/{tag_id}/judges/{judge_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("judge-tag association"),
)
async def remove_judge_from_tag(
    tag_id: PositiveInt64,
    judge_id: PositiveInt64,
    session: SessionDep,
) -> None:
    result = await crud.remove_judge_from_tag(session, tag_id, judge_id)
    if result is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "The judge did not have the tag.",
        )


@tags_router.get(
    "/{tag_id}/judges",
    responses=not_found_response("tag"),
)
async def list_judges_for_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> list[Judge]:
    if await crud.get_tag(session, tag_id) is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    db_judges = await crud.list_judges_for_tag(session, tag_id)
    return [Judge.model_validate(db_judge) for db_judge in db_judges]
