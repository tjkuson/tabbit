from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import insert
from sqlalchemy import literal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.round import ListRoundsQuery
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.round import RoundPatch
from tabbit.debating.rounds import Progress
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
class TabbitRoundNotFoundError(TabbitError):
    pass


async def create_round(
    session: AsyncSession,
    round_create: RoundCreate,
) -> Round:
    """Create a round, with the same availability as the one before.

    Args:
        session: The database session to use for the operation.
        round_create: The round creation data.

    Returns:
        The created round.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitRoundSequenceTakenError: If another round in the tournament has the
            sequence.
        TabbitLaterRoundDrawnError: If a later round has debates.
    """
    tournament_model = await session.get(models.Tournament, round_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_sequence_taken(
        session,
        round_create.tournament_id,
        round_create.sequence,
    ):
        raise TabbitRoundSequenceTakenError
    if await _is_later_round_drawn(
        session,
        round_create.tournament_id,
        round_create.sequence,
    ):
        raise TabbitLaterRoundDrawnError

    round_model = models.Round(
        name=round_create.name,
        abbreviation=round_create.abbreviation,
        tournament_id=round_create.tournament_id,
        sequence=round_create.sequence,
    )
    session.add(round_model)
    await session.flush()

    previous_round_id = (
        select(models.Round.id)
        .where(
            models.Round.tournament_id == round_create.tournament_id,
            models.Round.sequence < round_create.sequence,
        )
        .order_by(models.Round.sequence.desc())
        .limit(1)
        .scalar_subquery()
    )
    await session.execute(
        insert(models.UnavailableTeam).from_select(
            [
                models.UnavailableTeam.round_id,
                models.UnavailableTeam.team_id,
                models.UnavailableTeam.tournament_id,
            ],
            select(
                literal(round_model.id),
                models.UnavailableTeam.team_id,
                models.UnavailableTeam.tournament_id,
            ).where(models.UnavailableTeam.round_id == previous_round_id),
        ),
    )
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
    """Get a round via its ID.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to retrieve.

    Returns:
        The round if found, None otherwise.
    """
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

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to delete.

    Returns:
        The round ID if deleted, None if the round was not found.

    Raises:
        TabbitRoundDrawnError: If the round has debates.
    """
    if await is_round_drawn(session, round_id):
        raise TabbitRoundDrawnError(f"Round {round_id} has debates.")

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

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to patch.
        round_patch: The partial round data to apply.

    Returns:
        The updated round, None if no round was found with the given ID.

    Raises:
        TabbitRoundDrawnError: If the round has debates and would move.
        TabbitRoundSequenceTakenError: If another round in the tournament has the
            new sequence.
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
            round_patch.sequence,
        ):
            raise TabbitRoundSequenceTakenError
        if await _is_later_round_drawn(
            session,
            round_model.tournament_id,
            round_patch.sequence,
        ):
            raise TabbitLaterRoundDrawnError
        round_model.sequence = round_patch.sequence

    if round_patch.name is not Unset:
        round_model.name = round_patch.name
    if round_patch.abbreviation is not Unset:
        round_model.abbreviation = round_patch.abbreviation

    await session.flush()
    return round_model.to_schema()


async def list_rounds(
    session: AsyncSession,
    list_rounds_query: ListRoundsQuery,
) -> list[Round]:
    """List rounds with optional filtering and pagination.

    Args:
        session: The database session to use for the operation.
        list_rounds_query: The query parameters.

    Returns:
        The list of rounds matching the criteria.
    """
    query = (
        select(models.Round)
        .order_by(models.Round.tournament_id, models.Round.sequence)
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


async def list_round_details(
    session: AsyncSession,
    tournament_id: int,
) -> list[RoundDetails]:
    """List a tournament's rounds and their progress, in order of sequence."""
    rows = await session.execute(
        select(
            models.Round,
            func.count(models.Debate.id),
            func.count(models.Debate.id).filter(models.Debate.ballot_revision > 0),
        )
        .outerjoin(models.Debate, models.Debate.round_id == models.Round.id)
        .where(models.Round.tournament_id == tournament_id)
        .group_by(models.Round.id)
        .order_by(models.Round.sequence),
    )
    return [
        RoundDetails(
            id=round_model.id,
            tournament_id=round_model.tournament_id,
            sequence=round_model.sequence,
            name=round_model.name,
            abbreviation=round_model.abbreviation,
            progress=Progress(debates=debates, ballots=ballots),
        )
        for round_model, debates, ballots in rows
    ]


async def is_round_drawn(session: AsyncSession, round_id: int) -> bool:
    """Say whether a round has debates."""
    is_drawn = await session.scalars(
        select(exists().where(models.Debate.round_id == round_id)),
    )
    return is_drawn.one()


async def _is_sequence_taken(
    session: AsyncSession,
    tournament_id: int,
    sequence: int,
) -> bool:
    """Say whether a round in the tournament has this sequence."""
    is_taken = await session.scalars(
        select(
            exists().where(
                models.Round.tournament_id == tournament_id,
                models.Round.sequence == sequence,
            ),
        ),
    )
    return is_taken.one()


async def _is_later_round_drawn(
    session: AsyncSession,
    tournament_id: int,
    sequence: int,
) -> bool:
    """Say whether a round of the tournament after this sequence has debates."""
    is_drawn = await session.scalars(
        select(
            select(models.Debate.id)
            .join(models.Round)
            .where(
                models.Round.tournament_id == tournament_id,
                models.Round.sequence > sequence,
            )
            .exists(),
        ),
    )
    return is_drawn.one()
