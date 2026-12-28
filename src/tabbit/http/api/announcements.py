import http
from typing import Final
from typing import assert_never

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Response

from tabbit.database.operations import announcement as crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations.announcement import TabbitDrawChangedError
from tabbit.database.operations.team import TabbitTeamsNotFoundError
from tabbit.database.session import SessionDep
from tabbit.debating import announcements
from tabbit.debating.judges import TabbitJudgesNotFoundError
from tabbit.debating.positions import TabbitPositionsNotInFormatError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.http.api.enums import Tags
from tabbit.http.api.problems import DebatesNotInDraw
from tabbit.http.api.problems import DrawChanged
from tabbit.http.api.problems import JudgesNotFound
from tabbit.http.api.problems import PositionsNotInFormat
from tabbit.http.api.problems import RefusalError
from tabbit.http.api.problems import TeamsNotFound
from tabbit.http.api.problems import conflict_response
from tabbit.http.api.problems import not_found_response
from tabbit.http.api.schemas.announcement import Announcement
from tabbit.http.api.schemas.announcement import Changes
from tabbit.http.api.schemas.announcement import ShownDraw
from tabbit.http.api.schemas.fields import PositiveInt64

announcements_router: Final = APIRouter(
    prefix="/rounds/{round_id}/draw/announcement",
    tags=[Tags.ROUND],
)


@announcements_router.put(
    "",
    responses=not_found_response("draw")
    | conflict_response(
        PositionsNotInFormat,
        TeamsNotFound,
        JudgesNotFound,
        DebatesNotInDraw,
        DrawChanged,
    )
    | {
        http.HTTPStatus.CREATED: {
            "model": Announcement,
            "description": "The draw had not been announced.",
        },
    },
)
async def put_announcement(
    round_id: PositiveInt64,
    draw: ShownDraw,
    response: Response,
    session: SessionDep,
) -> Announcement:
    """Record that people have been told about the draw, as it was shown to them.

    It has to be the draw as it is now, except for debates that have been held.
    """
    if not await round_crud.is_round_drawn(session, round_id):
        raise HTTPException(http.HTTPStatus.NOT_FOUND, "Draw not found.")

    replaced = await crud.get_announcement(session, round_id)
    if replaced == announcements.Unannounced():
        response.status_code = http.HTTPStatus.CREATED
    try:
        announcement = await crud.announce_draw(session, round_id, draw.to_domain())
    except TabbitPositionsNotInFormatError as exc:
        raise RefusalError(PositionsNotInFormat()) from exc
    except TabbitTeamsNotFoundError as exc:
        raise RefusalError(TeamsNotFound(team_ids=sorted(exc.team_ids))) from exc
    except TabbitJudgesNotFoundError as exc:
        raise RefusalError(JudgesNotFound(judge_ids=sorted(exc.judge_ids))) from exc
    except TabbitOtherDrawError as exc:
        raise RefusalError(DebatesNotInDraw()) from exc
    except TabbitDrawChangedError as exc:
        changes = Changes.from_domain(exc.changes)
        raise RefusalError(DrawChanged(changes=changes)) from exc
    return Announcement.from_domain(announcement)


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


@announcements_router.get(
    "/changes",
    responses=not_found_response("announcement"),
)
async def list_changes(
    round_id: PositiveInt64,
    session: SessionDep,
) -> Changes:
    """List what has changed in the draw since people were told about it.

    A debate that has a result has been held, so nobody has to be told about it. A
    room that has been renamed counts as another room. If the sides had still to be
    decided by a toss, they do not count as a change. A judge whose debate was called
    off is listed as on no debate, unless they have joined another.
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
