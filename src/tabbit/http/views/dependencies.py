import http
from typing import Annotated

from fastapi import Depends
from fastapi import HTTPException

from tabbit.database.operations import break_category as break_category_crud
from tabbit.database.operations import breaks as breaks_crud
from tabbit.database.operations import conflict_kind as conflict_kind_crud
from tabbit.database.operations import debate as debate_crud
from tabbit.database.operations import institution as institution_crud
from tabbit.database.operations import round as round_crud
from tabbit.database.operations import tournament as crud
from tabbit.database.schemas.conflict_kind import ConflictKind
from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.institution import Institution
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


async def _list_institutions(
    tournament: TournamentDep,
    session: SessionDep,
) -> list[Institution]:
    return await institution_crud.list_institutions_in_tournament(
        session,
        tournament.id,
    )


type InstitutionsDep = Annotated[list[Institution], Depends(_list_institutions)]


async def _list_conflict_kinds(
    tournament: TournamentDep,
    session: SessionDep,
) -> list[ConflictKind]:
    return await conflict_kind_crud.list_conflict_kinds_in_tournament(
        session,
        tournament.id,
    )


type ConflictKindsDep = Annotated[list[ConflictKind], Depends(_list_conflict_kinds)]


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


async def _name_break_debates(round_: RoundDep, session: SessionDep) -> dict[int, str]:
    """Name each debate of an elimination round after its category, by debate ID.

    The debates are by category in order of sequence, then by number.
    """
    categories = await break_category_crud.list_break_categories_in_tournament(
        session,
        round_.tournament_id,
    )
    category_names = {category.id: category.name for category in categories}
    break_debates = await breaks_crud.list_break_debates_in_round(session, round_.id)
    return {
        break_debate.debate_id: (
            f"{category_names[break_debate.break_category_id]} {break_debate.number}"
        )
        for break_debate in break_debates
    }


type BreakDebateNamesDep = Annotated[dict[int, str], Depends(_name_break_debates)]


async def _get_current_round(rounds: RoundsDep) -> RoundDetails | None:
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
