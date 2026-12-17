"""Dependencies that several pages share."""

import http
from typing import Annotated

from fastapi import Depends
from fastapi import HTTPException

from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.http.api.schemas.fields import PositiveInt64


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


async def _get_round(rounds: RoundsDep, round_id: PositiveInt64) -> RoundDetails:
    for round_ in rounds:
        if round_.id == round_id:
            return round_

    raise HTTPException(http.HTTPStatus.NOT_FOUND)


type RoundDep = Annotated[RoundDetails, Depends(_get_round)]


async def _get_current_round(rounds: RoundsDep) -> RoundDetails | None:
    """Find the first round that is not finished. No later round can be drawn yet."""
    for round_ in rounds:
        if not round_.progress.is_finished:
            return round_

    return None


type CurrentRoundDep = Annotated[RoundDetails | None, Depends(_get_current_round)]


async def _get_debate(
    tournament: TournamentDep,
    debate_id: PositiveInt64,
    session: SessionDep,
) -> DebateDetails:
    debate = await debate_crud.get_debate_details(session, debate_id)
    if debate is None or debate.round.tournament_id != tournament.id:
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return debate


type DebateDep = Annotated[DebateDetails, Depends(_get_debate)]
