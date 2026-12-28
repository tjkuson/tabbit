"""The toss that decides the sides of an elimination debate."""

from typing import final

from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.revision import check_revision
from tabbit.database.operations.revision import record_change
from tabbit.database.schemas.debate import DebateDetails
from tabbit.exceptions import TabbitError


@final
class TabbitSidesDrawnError(TabbitError):
    pass


async def record_toss(
    session: AsyncSession,
    details: DebateDetails,
    first_team_id: int,
    *,
    revision: int,
) -> None:
    """Record which team has the side that speaks first, or correct it.

    A result stays with the teams, so correcting the toss does not change who won.
    `details` must have been read in the same transaction. `revision` is the revision
    of the debate that this changes. It does not matter if the team has that side
    already.

    Raises:
        TabbitSidesDrawnError: If the draw gave the teams their sides.
        TabbitTeamNotInDebateError: If the team is not in the debate.
        TabbitDebateChangedError: If the debate has a different revision.
    """
    debate_model = await session.get_one(models.Debate, details.id)
    if not debate_model.format.rules.has_toss(debate_model.round_kind):
        raise TabbitSidesDrawnError
    details.debate.positions.check_teams([first_team_id])
    toss_model = await session.get(models.Toss, details.id)
    if toss_model is not None and toss_model.first_team_id == first_team_id:
        return
    check_revision(details, revision)

    await record_change(session, details.id)
    await session.merge(
        models.Toss(
            debate_id=debate_model.id,
            round_kind=debate_model.round_kind,
            format=debate_model.format,
            first_team_id=first_team_id,
        ),
    )
    await session.flush()
