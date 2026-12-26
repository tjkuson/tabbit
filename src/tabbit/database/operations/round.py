from typing import assert_never
from typing import final

from sqlalchemy import ColumnElement
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import insert
from sqlalchemy import literal
from sqlalchemy import select
from sqlalchemy import tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.round import ListRoundsQuery
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.round import RoundPatch
from tabbit.debating.rounds import Progress
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitRoundSequenceTakenError(TabbitError):
    pass


@final
class TabbitLaterRoundDrawnError(TabbitError):
    pass


@final
class TabbitRoundDrawnError(TabbitError):
    pass


@final
class TabbitRoundInDrawnBreakError(TabbitError):
    pass


@final
class TabbitRoundNotFoundError(TabbitError):
    pass


def round_order(
    round_model: type[models.Round] = models.Round,
) -> tuple[ColumnElement[bool], InstrumentedAttribute[int]]:
    is_elimination = round_model.kind == RoundKind.ELIMINATION
    return is_elimination, round_model.sequence


async def create_round(
    session: AsyncSession,
    round_create: RoundCreate,
) -> Round:
    """Create a round, with the same availability as the one before.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitRoundSequenceTakenError: If another round of its kind in the tournament
            has the sequence.
        TabbitLaterRoundDrawnError: If a later round has debates.
    """
    tournament_model = await session.get(models.Tournament, round_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_sequence_taken(
        session,
        round_create.tournament_id,
        round_create.kind,
        round_create.sequence,
    ):
        raise TabbitRoundSequenceTakenError
    if await _is_later_round_drawn(
        session,
        round_create.tournament_id,
        round_create.kind,
        round_create.sequence,
    ):
        raise TabbitLaterRoundDrawnError

    round_model = models.Round(
        name=round_create.name,
        abbreviation=round_create.abbreviation,
        tournament_id=round_create.tournament_id,
        sequence=round_create.sequence,
        kind=round_create.kind,
        adjudication=round_create.adjudication,
    )
    session.add(round_model)
    await session.flush()

    is_elimination, sequence = round_order()
    previous_round_id = (
        select(models.Round.id)
        .where(
            models.Round.tournament_id == round_create.tournament_id,
            _is_held_before(round_create.kind, round_create.sequence),
        )
        .order_by(is_elimination.desc(), sequence.desc())
        .limit(1)
        .scalar_subquery()
    )
    match round_create.kind:
        case RoundKind.PRELIMINARY:
            await session.execute(
                insert(models.UnavailableTeam).from_select(
                    [
                        models.UnavailableTeam.round_id,
                        models.UnavailableTeam.team_id,
                        models.UnavailableTeam.tournament_id,
                        models.UnavailableTeam.round_kind,
                    ],
                    select(
                        literal(round_model.id),
                        models.UnavailableTeam.team_id,
                        models.UnavailableTeam.tournament_id,
                        models.UnavailableTeam.round_kind,
                    ).where(models.UnavailableTeam.round_id == previous_round_id),
                ),
            )
        case RoundKind.ELIMINATION:
            pass
        case _:  # pragma: no cover
            assert_never(round_create.kind)
    await session.execute(
        insert(models.UnavailableRoom).from_select(
            [
                models.UnavailableRoom.round_id,
                models.UnavailableRoom.room_id,
                models.UnavailableRoom.tournament_id,
            ],
            select(
                literal(round_model.id),
                models.UnavailableRoom.room_id,
                models.UnavailableRoom.tournament_id,
            ).where(models.UnavailableRoom.round_id == previous_round_id),
        ),
    )
    await session.execute(
        insert(models.UnavailableJudge).from_select(
            [
                models.UnavailableJudge.round_id,
                models.UnavailableJudge.judge_id,
                models.UnavailableJudge.tournament_id,
            ],
            select(
                literal(round_model.id),
                models.UnavailableJudge.judge_id,
                models.UnavailableJudge.tournament_id,
            ).where(models.UnavailableJudge.round_id == previous_round_id),
        ),
    )
    return round_model.to_schema()


async def get_round(
    session: AsyncSession,
    round_id: int,
) -> Round | None:
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None
    else:
        return round_model.to_schema()


async def delete_round(
    session: AsyncSession,
    round_id: int,
) -> int | None:
    """Delete a round that has not been drawn.

    Raises:
        TabbitRoundDrawnError: If the round has debates.
        TabbitRoundInDrawnBreakError: If a break category has the round, and has
            debates in another round.
    """
    if await is_round_drawn(session, round_id):
        raise TabbitRoundDrawnError(f"Round {round_id} has debates.")
    if await is_round_in_drawn_break(session, round_id):
        raise TabbitRoundInDrawnBreakError

    return await session.scalar(
        delete(models.Round)
        .where(models.Round.id == round_id)
        .returning(models.Round.id),
    )


async def patch_round(
    session: AsyncSession,
    round_id: int,
    round_patch: RoundPatch,
) -> Round | None:
    """Patch a round.

    Raises:
        TabbitRoundDrawnError: If the round has debates and would move.
        TabbitRoundSequenceTakenError: If another round of its kind in the tournament
            has the new sequence.
        TabbitLaterRoundDrawnError: If the round would move before a round that
            has debates.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    if (
        round_patch.sequence is not Unset
        and round_patch.sequence != round_model.sequence
    ):
        if await is_round_drawn(session, round_id):
            raise TabbitRoundDrawnError(f"Round {round_id} has debates.")
        if await _is_sequence_taken(
            session,
            round_model.tournament_id,
            round_model.kind,
            round_patch.sequence,
        ):
            raise TabbitRoundSequenceTakenError
        if await _is_later_round_drawn(
            session,
            round_model.tournament_id,
            round_model.kind,
            round_patch.sequence,
        ):
            raise TabbitLaterRoundDrawnError
        round_model.sequence = round_patch.sequence

    if round_patch.name is not Unset:
        round_model.name = round_patch.name
    if round_patch.abbreviation is not Unset:
        round_model.abbreviation = round_patch.abbreviation
    if round_patch.adjudication is not Unset:
        round_model.adjudication = round_patch.adjudication

    await session.flush()
    return round_model.to_schema()


async def list_rounds(
    session: AsyncSession,
    list_rounds_query: ListRoundsQuery,
) -> list[Round]:
    query = (
        select(models.Round)
        .order_by(models.Round.tournament_id, *round_order())
        .offset(list_rounds_query.offset)
        .limit(list_rounds_query.limit)
    )
    if list_rounds_query.name is not None:
        query = query.filter(
            models.Round.name.icontains(list_rounds_query.name, autoescape=True)
        )
    if list_rounds_query.tournament_id is not None:
        query = query.filter(
            models.Round.tournament_id == list_rounds_query.tournament_id
        )

    result = await session.execute(query)
    rounds = result.scalars().all()
    return [round_model.to_schema() for round_model in rounds]


async def is_any_preliminary_round_unfinished(
    session: AsyncSession,
    tournament_id: int,
) -> bool:
    rounds = await list_round_details(session, tournament_id)
    return any(
        round_.kind == RoundKind.PRELIMINARY and not round_.progress.is_finished
        for round_ in rounds
    )


async def list_round_details(
    session: AsyncSession,
    tournament_id: int,
) -> list[RoundDetails]:
    """List a tournament's rounds and their progress, in the order they are held."""
    rows = await session.execute(
        select(
            models.Round,
            func.count(models.Debate.id),
            func.count(models.Debate.id).filter(models.Debate.ballot_revision > 0),
        )
        .outerjoin(models.Debate, models.Debate.round_id == models.Round.id)
        .where(models.Round.tournament_id == tournament_id)
        .group_by(models.Round.id)
        .order_by(*round_order()),
    )
    return [
        RoundDetails(
            id=round_model.id,
            tournament_id=round_model.tournament_id,
            sequence=round_model.sequence,
            name=round_model.name,
            abbreviation=round_model.abbreviation,
            kind=round_model.kind,
            adjudication=round_model.adjudication,
            progress=Progress(debates=debates, ballots=ballots),
        )
        for round_model, debates, ballots in rows
    ]


async def is_round_drawn(session: AsyncSession, round_id: int) -> bool:
    is_drawn = await session.scalars(
        select(exists().where(models.Debate.round_id == round_id)),
    )
    return is_drawn.one()


async def is_round_in_drawn_break(session: AsyncSession, round_id: int) -> bool:
    is_in_drawn_break = await session.scalars(
        select(
            exists().where(
                models.BreakRound.round_id == round_id,
                models.BreakDebate.break_category_id
                == models.BreakRound.break_category_id,
            ),
        ),
    )
    return is_in_drawn_break.one()


async def _is_sequence_taken(
    session: AsyncSession,
    tournament_id: int,
    kind: RoundKind,
    sequence: int,
) -> bool:
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Round.tournament_id == tournament_id,
                models.Round.kind == kind,
                models.Round.sequence == sequence,
            ),
        ),
    )
    return is_taken.one()


async def _is_later_round_drawn(
    session: AsyncSession,
    tournament_id: int,
    kind: RoundKind,
    sequence: int,
) -> bool:
    is_drawn = await session.scalars(
        select(
            select(models.Debate.id)
            .join(models.Round)
            .where(
                models.Round.tournament_id == tournament_id,
                _is_held_after(kind, sequence),
            )
            .exists(),
        ),
    )
    return is_drawn.one()


def _is_held_before(kind: RoundKind, sequence: int) -> ColumnElement[bool]:
    return tuple_(*round_order()) < (kind == RoundKind.ELIMINATION, sequence)


def _is_held_after(kind: RoundKind, sequence: int) -> ColumnElement[bool]:
    return tuple_(*round_order()) > (kind == RoundKind.ELIMINATION, sequence)
