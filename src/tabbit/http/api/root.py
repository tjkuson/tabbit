import http
from typing import Final

from fastapi import APIRouter

from tabbit.http.api.announcements import announcements_router
from tabbit.http.api.break_categories import break_categories_router
from tabbit.http.api.conflict_kinds import conflict_kinds_router
from tabbit.http.api.debates import debates_router
from tabbit.http.api.feedback import feedback_router
from tabbit.http.api.institutions import institutions_router
from tabbit.http.api.judges import judges_router
from tabbit.http.api.motions import motions_router
from tabbit.http.api.panels import panels_router
from tabbit.http.api.preliminary_draws import preliminary_draws_router
from tabbit.http.api.problems import InvalidRequest
from tabbit.http.api.recorded_conflicts import recorded_conflicts_router
from tabbit.http.api.results import results_router
from tabbit.http.api.rooms import rooms_router
from tabbit.http.api.rounds import rounds_router
from tabbit.http.api.speakers import speakers_router
from tabbit.http.api.tags import tags_router
from tabbit.http.api.teams import teams_router
from tabbit.http.api.tournaments import tournaments_router

api_router: Final = APIRouter(
    prefix="/api/v1",
    responses={http.HTTPStatus.UNPROCESSABLE_CONTENT: {"model": InvalidRequest}},
)
api_router.include_router(announcements_router)
api_router.include_router(results_router)
api_router.include_router(break_categories_router)
api_router.include_router(conflict_kinds_router)
api_router.include_router(debates_router)
api_router.include_router(feedback_router)
api_router.include_router(institutions_router)
api_router.include_router(judges_router)
api_router.include_router(recorded_conflicts_router)
api_router.include_router(motions_router)
api_router.include_router(panels_router)
api_router.include_router(rooms_router)
api_router.include_router(rounds_router)
api_router.include_router(speakers_router)
api_router.include_router(tags_router)
api_router.include_router(teams_router)
api_router.include_router(tournaments_router)
api_router.include_router(preliminary_draws_router)
