"""Loading the debates of preliminary rounds, for each format to convert."""

from collections.abc import Collection

from sqlalchemy import ColumnElement
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.base import ExecutableOption

from tabbit.database import models
from tabbit.debating.rounds import RoundKind


async def list_preliminary_debates(
    session: AsyncSession,
    tournament_id: int,
    loading: Collection[ExecutableOption],
) -> list[models.Debate]:
    """List a tournament's preliminary debates, in order of round."""
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Debate.round)
        .where(*_is_preliminary(tournament_id))
        .options(
            contains_eager(models.Debate.round),
            selectinload(models.Debate.teams).joinedload(models.DebateTeam.position),
            *loading,
        )
        .order_by(models.Round.sequence, models.Debate.id),
    )
    return list(debate_models)


async def list_earlier_rounds(
    session: AsyncSession,
    round_model: models.Round,
    loading: Collection[ExecutableOption],
) -> list[tuple[models.Round, list[models.Debate]]]:
    """List the preliminary rounds before this one, in order, with their debates."""
    is_earlier = (
        *_is_preliminary(round_model.tournament_id),
        models.Round.sequence < round_model.sequence,
    )
    earlier_models = await session.scalars(
        select(models.Round).where(*is_earlier).order_by(models.Round.sequence),
    )
    debate_models = await session.scalars(
        select(models.Debate)
        .join(models.Debate.round)
        .where(*is_earlier)
        .options(
            contains_eager(models.Debate.round),
            selectinload(models.Debate.teams).joinedload(models.DebateTeam.position),
            *loading,
        )
        .order_by(models.Debate.id),
    )
    debates: dict[int, list[models.Debate]] = {}
    for debate_model in debate_models:
        debates.setdefault(debate_model.round_id, []).append(debate_model)
    return [
        (earlier_model, debates.get(earlier_model.id, []))
        for earlier_model in earlier_models
    ]


def _is_preliminary(tournament_id: int) -> tuple[ColumnElement[bool], ...]:
    return (
        models.Round.tournament_id == tournament_id,
        models.Round.kind == RoundKind.PRELIMINARY,
    )
