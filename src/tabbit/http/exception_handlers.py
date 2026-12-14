import http
import logging

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from tabbit.http.views.templating import templates

logger = logging.getLogger(__name__)


async def not_found_handler(request: Request, exc: HTTPException) -> Response:
    """Respond with a page, or with JSON under the API."""
    if request.url.path.startswith("/api/"):
        return await http_exception_handler(request, exc)

    return templates.TemplateResponse(
        request=request,
        name="404.html",
        status_code=exc.status_code,
    )


async def integrity_error_handler(
    _request: Request,
    exc: IntegrityError,
) -> JSONResponse:
    """Explain a constraint violation that the user can resolve.

    Raises:
        IntegrityError: If the violation is not a recognized one, which makes
            it a bug rather than a conflict.
    """
    messages = {
        "FOREIGN KEY constraint failed": "Referenced resource does not exist",
        "UNIQUE constraint failed: team.tournament_id, team.name": (
            "A team with this name already exists in this tournament"
        ),
        "UNIQUE constraint failed: round.tournament_id, round.sequence": (
            "A round with this sequence already exists in this tournament"
        ),
        (
            "UNIQUE constraint failed: "
            "ballot_speaker_points.ballot_id, ballot_speaker_points.speaker_id"
        ): "This speaker already has points recorded for this ballot",
        (
            "UNIQUE constraint failed: "
            "ballot_team_score.ballot_id, ballot_team_score.team_id"
        ): "This team already has a score recorded for this ballot",
        "UNIQUE constraint failed: tag.tournament_id, tag.name": (
            "A tag with this name already exists in this tournament"
        ),
        "UNIQUE constraint failed: speaker_tag.speaker_id, speaker_tag.tag_id": (
            "This speaker is already associated with this tag"
        ),
        "UNIQUE constraint failed: judge_tag.judge_id, judge_tag.tag_id": (
            "This judge is already associated with this tag"
        ),
        "UNIQUE constraint failed: tournament.slug": (
            "A tournament with this slug already exists"
        ),
    }
    message = messages.get(str(exc.orig))
    if message is None:
        raise exc

    logger.info("Constraint violation.", extra={"violation": message})
    return JSONResponse(
        status_code=http.HTTPStatus.CONFLICT,
        content={"detail": message},
    )
