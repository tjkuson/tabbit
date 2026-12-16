from typing import assert_never

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import DecidedDebate
from tabbit.debating.british_parliamentary import UndecidedDebate


async def save_ballot(
    session: AsyncSession,
    debate_id: int,
    ballot: Ballot,
) -> bool | None:
    """Save the ballot for a debate, replacing any earlier one.

    Args:
        session: The database session to use for the operation.
        debate_id: The ID of the debate.
        ballot: The ballot to save.

    Returns:
        Whether there was an earlier ballot, None if the debate was not found.
    """
    debate_model = await session.get(
        models.Debate,
        debate_id,
        options=[selectinload(models.Debate.teams)],
    )
    if debate_model is None:
        return None

    earlier_speeches = await session.scalars(
        delete(models.Speech)
        .where(models.Speech.debate_id == debate_id)
        .returning(models.Speech.sequence),
    )
    replaced = earlier_speeches.first() is not None

    session.add_all(
        models.Speech(
            debate_id=debate_id,
            team_id=team.team_id,
            sequence=sequence,
            speaker_id=speech.speaker_id,
            points=speech.points,
        )
        for team in debate_model.teams
        for sequence, speech in enumerate(ballot.speeches[team.position], start=1)
    )
    await session.flush()
    return replaced


async def get_ballot(
    session: AsyncSession,
    debate_id: int,
) -> Ballot | None:
    """Get the ballot for a debate.

    Args:
        session: The database session to use for the operation.
        debate_id: The ID of the debate.

    Returns:
        The ballot if found, None otherwise.
    """
    debate_model = await session.get(
        models.Debate,
        debate_id,
        options=[
            selectinload(models.Debate.teams).selectinload(models.DebateTeam.speeches),
        ],
    )
    if debate_model is None:
        return None

    debate = debate_model.to_domain()
    match debate:
        case DecidedDebate(ballot=ballot):
            return ballot
        case UndecidedDebate():
            return None
        case _:  # pragma: no cover
            assert_never(debate)
