from sqlalchemy import delete
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.debate import Debate
from tabbit.debating.british_parliamentary import draw_at_random
from tabbit.exceptions import TabbitRoundDrawnError
from tabbit.exceptions import TabbitRoundHasBallotsError


async def create_random_draw(
    session: AsyncSession,
    round_id: int,
) -> list[Debate] | None:
    """Draw every team in the tournament into debates at random.

    Args:
        session: The database session to use for the operation.
        round_id: The ID of the round to draw.

    Returns:
        The debates in the draw, None if the round was not found.

    Raises:
        TabbitRoundDrawnError: If the round already has debates.
        TabbitTeamCountError: If there are no teams, or some debates would be
            short of teams.
    """
    round_model = await session.get(models.Round, round_id)
    if round_model is None:
        return None

    debate_ids = await session.scalars(
        select(models.Debate.id).where(models.Debate.round_id == round_id),
    )
    if debate_ids.first() is not None:
        raise TabbitRoundDrawnError(f"Round {round_id} already has debates.")

    team_ids = await session.scalars(
        select(models.Team.id).where(
            models.Team.tournament_id == round_model.tournament_id,
        ),
    )
    debate_models = [
        models.Debate(
            round_id=round_id,
            teams=[
                models.DebateTeam(
                    tournament_id=round_model.tournament_id,
                    team_id=team_id,
                    position=position,
                )
                for position, team_id in debate.team_ids.items()
            ],
        )
        for debate in draw_at_random(team_ids.all())
    ]
    session.add_all(debate_models)
    await session.commit()
    return [debate_model.to_schema() for debate_model in debate_models]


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
    debate_ids = await session.scalars(
        select(models.Debate.id).where(models.Debate.round_id == round_id),
    )
    if debate_ids.first() is not None:
        raise TabbitRoundHasBallotsError(f"Round {round_id} has ballots.")

    await session.commit()
    return round_id
