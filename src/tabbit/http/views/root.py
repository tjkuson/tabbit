from typing import Final

from fastapi import APIRouter

from tabbit.http.views.availability import availability_router
from tabbit.http.views.breaks import breaks_router
from tabbit.http.views.british_parliamentary import elimination_results_router
from tabbit.http.views.british_parliamentary import preliminary_results_router
from tabbit.http.views.conflicts import conflicts_router
from tabbit.http.views.edit_draw import edit_draw_router
from tabbit.http.views.feedback import feedback_router
from tabbit.http.views.institutions import institutions_router
from tabbit.http.views.judges import judges_router
from tabbit.http.views.panels import panels_router
from tabbit.http.views.results import results_router
from tabbit.http.views.room_allocation import room_allocation_router
from tabbit.http.views.rooms import rooms_router
from tabbit.http.views.rounds import rounds_router
from tabbit.http.views.standings import standings_router
from tabbit.http.views.tags import tags_router
from tabbit.http.views.teams import teams_router
from tabbit.http.views.toss import toss_router
from tabbit.http.views.tournaments import tournaments_router
from tabbit.http.views.wsdc import wsdc_router
from tabbit.http.views.wsdc_result import wsdc_results_router

views_router: Final = APIRouter(include_in_schema=False)

views_router.include_router(tournaments_router)
views_router.include_router(institutions_router)
views_router.include_router(teams_router)
views_router.include_router(judges_router)
views_router.include_router(conflicts_router)
views_router.include_router(rooms_router)
views_router.include_router(rounds_router)
views_router.include_router(availability_router)
views_router.include_router(room_allocation_router)
views_router.include_router(edit_draw_router)
views_router.include_router(panels_router)
views_router.include_router(feedback_router)
views_router.include_router(results_router)
views_router.include_router(toss_router)
views_router.include_router(preliminary_results_router)
views_router.include_router(elimination_results_router)
views_router.include_router(wsdc_router)
views_router.include_router(wsdc_results_router)
views_router.include_router(breaks_router)
views_router.include_router(tags_router)
views_router.include_router(standings_router)
