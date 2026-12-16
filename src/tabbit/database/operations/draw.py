import asyncio
import secrets

from sqlalchemy import and_
from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.round import is_round_drawn
from tabbit.database.schemas.debate import Debate
from tabbit.database.session import write_transaction
from tabbit.debating import british_parliamentary
from tabbit.exceptions import TabbitRoundDrawnError
from tabbit.exceptions import TabbitRoundHasBallotsError


async def create_draw(
    session: AsyncSession,
    round_id: int,
) -> list[Debate] | None:
    """Draw every team in the tournament into debates, using earlier results.

    The write lock is held while the draw is worked out, so that the results it
    is drawn from cannot change before it is saved. The draw is worked out in
    another thread, so that the event loop is not held up.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to draw.

    Returns:
        The debates in the draw, None if the round was not found.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or is
            missing a ballot.
        TabbitTeamCountError: If there are no teams, or some debates would be
            short of teams.
    """
    async with write_transaction(session):
        round_model = await session.get(models.Round, round_id)
        if round_model is None:
            return None

        histories = await _histories(session, round_model)
        debates = await asyncio.to_thread(
            british_parliamentary.draw,
            histories,
            secrets.randbelow,
        )
        debate_models = [
            models.Debate.from_domain(round_model, debate) for debate in debates
        ]
        session.add_all(debate_models)
        await session.flush()
        return [debate_model.to_schema() for debate_model in debate_models]


async def _histories(
    session: AsyncSession,
    round_model: models.Round,
) -> dict[int, british_parliamentary.TeamHistory]:
    """Work out each team's history before a round that has not been drawn.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitRoundUnfinishedError: If an earlier round has not been drawn, or is
            missing a ballot.
    """
    if await is_round_drawn(session, round_model.id):
        raise TabbitRoundDrawnError(f"Round {round_model.id} already has debates.")

    team_ids = await session.scalars(
        select(models.Team.id).where(
            models.Team.tournament_id == round_model.tournament_id,
        ),
    )
    is_earlier = and_(
        models.Round.tournament_id == round_model.tournament_id,
        models.Round.sequence < round_model.sequence,
    )
    earlier_round_ids = await session.scalars(select(models.Round.id).where(is_earlier))
    debates_by_round: dict[
        int,
        list[british_parliamentary.Debate | british_parliamentary.DecidedDebate],
    ] = {earlier_round_id: [] for earlier_round_id in earlier_round_ids}
    earlier_debates = await session.scalars(
        select(models.Debate)
        .join(models.Round)
        .where(is_earlier)
        .options(
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ),
    )
    for debate_model in earlier_debates:
        debates_by_round[debate_model.round_id].append(debate_model.to_domain())

    return british_parliamentary.team_histories(
        team_ids.all(),
        debates_by_round.values(),
    )


async def delete_draw(
    session: AsyncSession,
    round_id: int,
) -> int | None:
    """Delete every debate in a round.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round.

    Returns:
        The round ID if deleted, None if the round was not found.

    Raises:
        TabbitRoundHasBallotsError: If any of the debates has a ballot.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    has_ballots = (
        select(models.Speech)
        .join(models.DebateTeam)
        .where(models.DebateTeam.round_id == round_id)
        .exists()
    )
    # If this were a separate check, a ballot could be saved just after it and then
    # be deleted too.
    await session.execute(
        delete(models.Debate).where(models.Debate.round_id == round_id, ~has_ballots),
    )
    if await is_round_drawn(session, round_id):
        raise TabbitRoundHasBallotsError(f"Round {round_id} has ballots.")

    await session.commit()
    return round_id
