"""Editing the teams in a round's draw by hand."""

from collections.abc import Mapping

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.debate import list_debates_in_rounds
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.feedback import list_debates_with_feedback
from tabbit.database.operations.revision import record_change
from tabbit.database.operations.room_allocation import replace_lost_rooms
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.operations.team import check_teams
from tabbit.database.operations.team_availability import list_team_availability
from tabbit.debating.debates import DebateId
from tabbit.debating.draw_edits import Edit
from tabbit.debating.draw_edits import EditableDebate
from tabbit.debating.draw_edits import EditedDraw
from tabbit.debating.draw_edits import check_edits
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitEliminationRoundError


async def edit_draw(
    session: AsyncSession,
    round_id: int,
    edits: Mapping[DebateId, Edit],
) -> None:
    """Change the teams or positions in a round's debates, all at the same time.

    A team that joins the draw becomes available for the round, and one that leaves it
    becomes unavailable. The revision does not matter for a debate that already has
    these teams in these positions.

    Raises:
        TabbitEliminationRoundError: If the round is an elimination round.
        TabbitOtherDrawError: If one of the debates is not in the draw.
        TabbitDebateChangedError: If one of the debates has a different revision.
        TabbitTeamsNotFoundError: If a team is not in the tournament.
        TabbitPositionsNotInFormatError: If the positions are another format's.
        TabbitDebateHeldError: If a debate that has a result would have other teams.
        TabbitDebateHasFeedbackError: If a debate that has feedback would.
        TabbitTeamWithdrewError: If a team that has withdrawn would join the draw, or
            make a debate a forfeit.
        TabbitTeamInMultipleDebatesError: If a team would be in two debates.
        TabbitLaterRoundDrawnError: If a debate would have other teams, and an
            elimination round has debates.
        TabbitRoomShortageError: If debates would no longer be forfeits, and there
            are too few rooms for them.
    """
    round_model = await session.get_one(models.Round, round_id)
    if round_model.kind != RoundKind.PRELIMINARY:
        raise TabbitEliminationRoundError

    team_ids = {
        team_id
        for edit in edits.values()
        for team_id in edit.positions.team_ids.values()
    }
    await check_teams(session, round_model.tournament_id, team_ids)
    debates = await list_debates_in_rounds(session, [round_id])
    with_feedback = await list_debates_with_feedback(session, round_id)
    availability = await list_team_availability(session, round_id)
    edited = check_edits(
        {
            DebateId(debate.id): EditableDebate(
                positions=debate.debate.positions,
                revision=debate.revision,
                status=debate.status,
                has_feedback=DebateId(debate.id) in with_feedback,
            )
            for debate in debates
        },
        edits,
        withdrawn={entry.team.id for entry in availability if entry.has_withdrawn},
    )
    if not edited.keeps_teams and await is_any_round_drawn(
        session, round_model.tournament_id, RoundKind.ELIMINATION
    ):
        raise TabbitLaterRoundDrawnError

    async with session.begin_nested():
        await _move_teams(session, round_model, edited)
        await _put_in_positions(session, round_model, edited)
        for debate_id in edited.debates:
            await record_change(session, debate_id)
        await replace_lost_rooms(session, round_id, edited.going_ahead)


async def _move_teams(
    session: AsyncSession,
    round_model: models.Round,
    edited: EditedDraw,
) -> None:
    for debate_id, debate in edited.debates.items():
        await session.execute(
            delete(models.DebateTeam).where(
                models.DebateTeam.debate_id == debate_id,
                models.DebateTeam.team_id.in_(debate.leaving),
            ),
        )
    session.add_all(
        models.DebateTeam(
            debate_id=debate_id,
            round_id=round_model.id,
            tournament_id=round_model.tournament_id,
            team_id=team_id,
        )
        for debate_id, debate in edited.debates.items()
        for team_id in debate.joining
    )
    await session.execute(
        delete(models.UnavailableTeam).where(
            models.UnavailableTeam.round_id == round_model.id,
            models.UnavailableTeam.team_id.in_(edited.joining),
        ),
    )
    session.add_all(
        models.UnavailableTeam(
            round_id=round_model.id,
            team_id=team_id,
            tournament_id=round_model.tournament_id,
            round_kind=round_model.kind,
        )
        for team_id in edited.leaving
    )
    await session.flush()


async def _put_in_positions(
    session: AsyncSession,
    round_model: models.Round,
    edited: EditedDraw,
) -> None:
    await session.execute(
        delete(models.DebatePosition).where(
            models.DebatePosition.debate_id.in_(edited.debates),
        ),
    )
    session.add_all(
        models.DebatePosition(
            debate_id=debate_id,
            position_name=position.name,
            team_id=team_id,
            round_kind=round_model.kind,
            format=round_model.format,
        )
        for debate_id, debate in edited.debates.items()
        for position, team_id in debate.positions.team_ids.items()
    )
    await session.flush()
