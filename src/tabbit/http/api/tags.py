import http
import logging
from typing import Annotated
from typing import Final

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query

from tabbit.database.operations import tag as crud
from tabbit.database.schemas import tag as db_schemas
from tabbit.database.session import SessionDep
from tabbit.exceptions import TabbitSpeakersNotFoundError
from tabbit.http.api.enums import Tags
from tabbit.http.api.responses import conflict_response
from tabbit.http.api.responses import not_found_response
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.api.schemas.judge import Judge
from tabbit.http.api.schemas.speaker import Speaker
from tabbit.http.api.schemas.tag import AddJudgesToTag
from tabbit.http.api.schemas.tag import AddSpeakersToTag
from tabbit.http.api.schemas.tag import ListTagsQuery
from tabbit.http.api.schemas.tag import Tag
from tabbit.http.api.schemas.tag import TagCreate
from tabbit.http.api.schemas.tag import TagID
from tabbit.http.api.schemas.tag import TagPatch

logger = logging.getLogger(__name__)

tags_router: Final = APIRouter(
    prefix="/tag",
    tags=[Tags.TAG],
)


@tags_router.post(
    "/create",
    responses=conflict_response(
        "A tag with this name already exists in this tournament, "
        "or the tournament does not exist"
    ),
)
async def create_tag(
    tag: TagCreate,
    session: SessionDep,
) -> TagID:
    """Create a tag."""
    db_tag = db_schemas.TagCreate(**tag.model_dump())
    tag_id = await crud.create_tag(session, db_tag)
    logger.info("Created tag.", extra={"tag_id": tag_id})
    return TagID(id=tag_id)


@tags_router.get(
    "/{tag_id}",
    responses=not_found_response("tag"),
)
async def get_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> Tag:
    """Get a tag using its ID."""
    db_tag = await crud.get_tag(session, tag_id)
    if db_tag is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    logger.info("Got tag by ID.", extra={"tag_id": tag_id})
    return Tag.model_validate(db_tag)


@tags_router.delete(
    "/{tag_id}",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("tag"),
)
async def delete_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> None:
    """Delete an existing tag."""
    deleted_id = await crud.delete_tag(session, tag_id)
    if deleted_id is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    logger.info("Deleted tag by ID.", extra={"tag_id": tag_id})


@tags_router.patch(
    "/{tag_id}",
    responses=not_found_response("tag")
    | conflict_response("A tag with this name already exists in this tournament"),
)
async def patch_tag(
    tag_id: PositiveInt64,
    tag_patch: TagPatch,
    session: SessionDep,
) -> Tag:
    """Patch an existing tag."""
    patch_data = tag_patch.model_dump()
    db_patch = db_schemas.TagPatch(**patch_data)
    db_tag = await crud.patch_tag(session, tag_id, db_patch)
    if db_tag is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    logger.info(
        "Patched tag.",
        extra={"tag_patch": tag_patch},
    )
    return Tag.model_validate(db_tag)


@tags_router.get("/")
async def list_tags(
    query: Annotated[ListTagsQuery, Query()],
    session: SessionDep,
) -> list[Tag]:
    """List tags with optional filtering and pagination."""
    db_query = db_schemas.ListTagsQuery(**query.model_dump())
    db_tags = await crud.list_tags(session, db_query)
    logger.info("Listed tags.", extra={"query": query})
    return [Tag.model_validate(db_tag) for db_tag in db_tags]


@tags_router.post(
    "/{tag_id}/speakers",
    responses=conflict_response(
        "A speaker already has this tag, or is not in the same tournament"
    )
    | not_found_response("tag"),
)
async def add_speakers_to_tag(
    tag_id: PositiveInt64,
    add_speakers: AddSpeakersToTag,
    session: SessionDep,
) -> TagID:
    """Add speakers to a tag."""
    try:
        result = await crud.add_speakers_to_tag(
            session,
            tag_id,
            add_speakers.speaker_ids,
        )
    except TabbitSpeakersNotFoundError as exc:
        raise HTTPException(
            http.HTTPStatus.CONFLICT,
            f"Speakers not found in the tag's tournament: {sorted(exc.speaker_ids)}.",
        ) from exc
    if result is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    logger.info(
        "Added speakers to tag.",
        extra={"tag_id": tag_id, "speaker_ids": add_speakers.speaker_ids},
    )
    return TagID(id=result)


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
    """Remove a speaker from a tag."""
    result = await crud.remove_speaker_from_tag(session, tag_id, speaker_id)
    if result is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Speaker-tag association not found.",
        )

    logger.info(
        "Removed speaker from tag.",
        extra={"tag_id": tag_id, "speaker_id": speaker_id},
    )


@tags_router.get("/{tag_id}/speakers")
async def list_speakers_for_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> list[Speaker]:
    """List speakers associated with a tag."""
    db_speakers = await crud.list_speakers_for_tag(session, tag_id)
    logger.info("Listed speakers for tag.", extra={"tag_id": tag_id})
    return [Speaker.model_validate(db_speaker) for db_speaker in db_speakers]


@tags_router.post(
    "/{tag_id}/judges",
    responses=conflict_response(
        "A judge already has this tag, or is not in the same tournament"
    )
    | not_found_response("tag"),
)
async def add_judges_to_tag(
    tag_id: PositiveInt64,
    add_judges: AddJudgesToTag,
    session: SessionDep,
) -> TagID:
    """Add judges to a tag."""
    result = await crud.add_judges_to_tag(session, tag_id, add_judges.judge_ids)
    if result is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Tag not found.")

    logger.info(
        "Added judges to tag.",
        extra={"tag_id": tag_id, "judge_ids": add_judges.judge_ids},
    )
    return TagID(id=result)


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
    """Remove a judge from a tag."""
    result = await crud.remove_judge_from_tag(session, tag_id, judge_id)
    if result is None:
        raise HTTPException(
            http.HTTPStatus.NOT_FOUND,
            "Judge-tag association not found.",
        )

    logger.info(
        "Removed judge from tag.",
        extra={"tag_id": tag_id, "judge_id": judge_id},
    )


@tags_router.get("/{tag_id}/judges")
async def list_judges_for_tag(
    tag_id: PositiveInt64,
    session: SessionDep,
) -> list[Judge]:
    """List judges associated with a tag."""
    db_judges = await crud.list_judges_for_tag(session, tag_id)
    logger.info("Listed judges for tag.", extra={"tag_id": tag_id})
    return [Judge.model_validate(db_judge) for db_judge in db_judges]
