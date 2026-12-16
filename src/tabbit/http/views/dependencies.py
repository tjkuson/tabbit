"""Dependencies that several pages share."""

import http
from typing import Annotated

from fastapi import Depends
from fastapi import HTTPException

from tabbit.database.operations import round as round_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep


async def _get_tournament(slug: str, session: SessionDep) -> Tournament:
    tournament = await crud.get_tournament_by_slug(session, slug)
    if tournament is None:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return tournament


type TournamentDep = Annotated[Tournament, Depends(_get_tournament)]


async def _list_rounds(
    tournament: TournamentDep,
    session: SessionDep,
) -> list[RoundDetails]:
    return await round_crud.list_round_details(session, tournament.id)


type RoundsDep = Annotated[list[RoundDetails], Depends(_list_rounds)]


async def _get_current_round(rounds: RoundsDep) -> RoundDetails | None:
    """Find the first round that is not finished. No later round can be drawn yet."""
    for round_ in rounds:
        if not round_.progress.is_finished:
            return round_

    return None


type CurrentRoundDep = Annotated[RoundDetails | None, Depends(_get_current_round)]
