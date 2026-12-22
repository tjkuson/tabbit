"""HTTP API endpoints for what people have been told about a round's draw."""

import http
from typing import Final
from typing import assert_never

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import announcement as crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations.announcement import TabbitChangesOutOfDateError
from tabbit.database.operations.announcement import TabbitDrawChangedError
from tabbit.database.operations.announcement import TabbitDrawUnannouncedError
from tabbit.database.session import SessionDep
from tabbit.debating import announcements
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import ChangesOutOfDate
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import DrawChanged
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.announcement import Announcement
from tabbit.http.api.schemas.announcement import Changes
from tabbit.http.api.schemas.fields import PositiveInt64

announcements_router: Final = APIRouter(
    prefix="/rounds/{round_id}/draw/announcement",
    tags=[Tags.ROUND],
)


@announcements_router.put(
    "",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("draw")
    | conflict_response(
        "A judge is not in the tournament; the request does not give the draw's "
        "debates; or people have to be told how the draw differs from the one that "
        "the request gives",
        JudgesNotFound,
        DebatesNotInDraw,
        DrawChanged,
    )
    | {http.HTTPStatus.CREATED: {"description": "The draw had not been announced."}},
)
async def put_announcement(
    round_id: PositiveInt64,
    announcement: Announcement,
    session: SessionDep,
) -> Response:
    """Record that people have been told about the draw, as it is now.

    Give the draw as it was shown to them. If it has changed since then in a way
    that they have to be told, nothing is recorded, and the refusal lists what they
    have yet to be told. This replaces what they were told before, and can be done
    before every debate has a chair.
    """
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    replaced = await crud.get_announcement(session, round_id)
    try:
        await crud.announce_draw(session, round_id, announcement.to_domain())
    except TabbitJudgesNotFoundError as exc:
        raise RefusalError(JudgesNotFound(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitDrawChangedError as exc:
        changes = Changes.from_domain(exc.changes)
        raise RefusalError(DrawChanged(changes=changes)) from exc
    match replaced:
        case announcements.Unannounced():
            return Response(status_code=http.HTTPStatus.CREATED)
        case announcements.Announcement():
            return Response(status_code=http.HTTPStatus.NO_CONTENT)
        case _:  # pragma: no cover
            assert_never(replaced)


@announcements_router.get(
    "",
    responses=not_found_response("announcement"),
)
async def get_announcement(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Announcement:
    """Get the draw as it was when people were last told about it.

    The debates, and the judges on each, are in order of ID.
    """
    announcement = await crud.get_announcement(session, round_id)
    match announcement:
        case announcements.Unannounced():
            raise HTTPException(http.HTTPStatus.NOT_FOUND, "Announcement not found.")
        case announcements.Announcement():
            return Announcement.from_domain(announcement)
        case _:  # pragma: no cover
            assert_never(announcement)


@announcements_router.patch(
    "",
    status_code=http.HTTPStatus.NO_CONTENT,
    responses=not_found_response("announcement")
    | conflict_response(
        "The request does not give the changes since the draw was announced",
        ChangesOutOfDate,
    ),
)
async def patch_announcement(
    round_id: PositiveInt64,
    changes: Changes,
    session: SessionDep,
) -> None:
    """Record that people have been told what has changed since the announcement.

    Give the changes as they were listed for them. If those are not the changes
    there are now, nothing is recorded, and the refusal lists the ones there are.
    People then know the draw as it is now, which replaces what they were told
    before.
    """
    try:
        await crud.announce_changes(session, round_id, changes.to_domain())
    except TabbitDrawUnannouncedError as exc:
        detail = "Announcement not found."
        raise HTTPException(http.HTTPStatus.NOT_FOUND, detail) from exc
    except TabbitChangesOutOfDateError as exc:
        current = Changes.from_domain(exc.changes)
        raise RefusalError(ChangesOutOfDate(changes=current)) from exc


@announcements_router.get(
    "/changes",
    responses=not_found_response("announcement"),
)
async def list_changes(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Changes:
    """List what has changed in the draw since people were told about it.

    A debate that has a ballot has been held, so nobody has to be told about it. A
    room that has been renamed counts as another room.
    """
    announcement = await crud.get_announcement(session, round_id)
    match announcement:
        case announcements.Unannounced():
            raise HTTPException(http.HTTPStatus.NOT_FOUND, "Announcement not found.")
        case announcements.Announcement():
            changes = await crud.list_changes_since(session, round_id, announcement)
            return Changes.from_domain(changes)
        case _:  # pragma: no cover
            assert_never(announcement)
