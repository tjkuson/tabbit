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
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from tabbit.database import models
from tabbit.database.operations.draw_schedule import is_drawn_in_advance
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.round import RoundCreate
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.round import RoundPatch
from tabbit.debating.rounds import Progress
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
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


@final
class TabbitRoundMissedByTeamError(TabbitError):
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

    Its smallest panel is the same too, unless `round_create` has one.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitRoundSequenceTakenError: If another round of its kind in the tournament
            has the sequence.
        TabbitLaterRoundDrawnError: If a later round has debates.
        TabbitDrawnInAdvanceError: If the round is preliminary, and the tournament has
            already drawn all of those at once.
        TabbitNoPreparedRoundsError: If the round is prepared, and the tournament's
            format has no prepared rounds.
        TabbitEvenPanelError: If the smallest panel is even, and the format's panels
            are odd.
    """
    tournament_model = await session.get(models.Tournament, round_create.tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    rules = tournament_model.format.rules
    rules.check_preparation(round_create.preparation_choice)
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
    if round_create.smallest_panel is Unset:
        previous_smallest_panel = await session.scalar(
            select(models.Round.smallest_panel).where(
                models.Round.id == previous_round_id,
            ),
        )
        if previous_smallest_panel is None:
            smallest_panel = rules.usual_smallest_panel
        else:
            smallest_panel = previous_smallest_panel
    else:
        smallest_panel = round_create.smallest_panel
    rules.panel_sizes.check(smallest_panel)
    if await _is_sequence_taken(
        session,
        round_create.tournament_id,
        round_create.kind,
        round_create.sequence,
    ):
        raise TabbitRoundSequenceTakenError
    if await is_later_round_drawn(
        session,
        round_create.tournament_id,
        round_create.kind,
        round_create.sequence,
    ):
        raise TabbitLaterRoundDrawnError
    if round_create.kind == RoundKind.PRELIMINARY and await _is_draw_complete(
        session,
        round_create.tournament_id,
    ):
        raise TabbitDrawnInAdvanceError

    round_model = models.Round(
        name=round_create.name,
        abbreviation=round_create.abbreviation,
        tournament_id=round_create.tournament_id,
        format=tournament_model.format,
        sequence=round_create.sequence,
        kind=round_create.kind,
        adjudication=round_create.adjudication,
        preparation_choice=round_create.preparation_choice,
        smallest_panel=smallest_panel,
    )
    session.add(round_model)
    await session.flush()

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
    await session.refresh(round_model)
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
        TabbitRoundMissedByTeamError: If the round is the first that a team misses after
            withdrawing.
    """
    if await is_round_drawn(session, round_id):
        raise TabbitRoundDrawnError(f"Round {round_id} has debates.")
    if await is_round_in_drawn_break(session, round_id):
        raise TabbitRoundInDrawnBreakError
    if await _is_first_missed_by_team(session, round_id):
        raise TabbitRoundMissedByTeamError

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
        TabbitRoundMissedByTeamError: If the move would change which rounds a team
            misses after withdrawing.
        TabbitNoPreparedRoundsError: If the round would be prepared, and the
            tournament's format has no prepared rounds.
        TabbitEvenPanelError: If the smallest panel would be even, and the format's
            panels are odd.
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
        if await is_later_round_drawn(
            session,
            round_model.tournament_id,
            round_model.kind,
            round_patch.sequence,
        ):
            raise TabbitLaterRoundDrawnError
        if await _is_first_missed_round_passed(
            session,
            round_model,
            round_patch.sequence,
        ):
            raise TabbitRoundMissedByTeamError
        round_model.sequence = round_patch.sequence

    if round_patch.name is not Unset:
        round_model.name = round_patch.name
    if round_patch.abbreviation is not Unset:
        round_model.abbreviation = round_patch.abbreviation
    if round_patch.adjudication is not Unset:
        round_model.adjudication = round_patch.adjudication
    if round_patch.preparation_choice is not Unset:
        round_model.format.rules.check_preparation(round_patch.preparation_choice)
        round_model.preparation_choice = round_patch.preparation_choice
    if round_patch.smallest_panel is not Unset:
        round_model.format.rules.panel_sizes.check(round_patch.smallest_panel)
        round_model.smallest_panel = round_patch.smallest_panel

    await session.flush()
    await session.refresh(round_model)
    return round_model.to_schema()


async def change_smallest_panels(
    session: AsyncSession,
    tournament_id: int,
    judge_count: int,
) -> None:
    """Change the smallest panel of every round in a tournament without a result.

    Raises:
        TabbitEvenPanelError: If it is even, and the format's panels are odd.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    tournament_model.format.rules.panel_sizes.check(judge_count)
    has_result = exists().where(
        models.Debate.round_id == models.Round.id,
        models.Debate.result.has(),
    )
    await session.execute(
        update(models.Round)
        .where(models.Round.tournament_id == tournament_id, ~has_result)
        .values(smallest_panel=judge_count),
    )


async def list_rounds(session: AsyncSession, tournament_id: int) -> list[Round]:
    """List a tournament's rounds, in the order they are held."""
    round_models = await session.scalars(
        select(models.Round)
        .where(models.Round.tournament_id == tournament_id)
        .order_by(*round_order()),
    )
    return [round_model.to_schema() for round_model in round_models]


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
            func.count(models.Debate.id).filter(~models.is_decided()),
            func.count(models.Debate.id).filter(models.Debate.result.has()),
            func.count(models.Debate.id).filter(models.is_forfeit()),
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
            preparation_choice=round_model.preparation_choice,
            preparation=round_model.preparation,
            smallest_panel=round_model.smallest_panel,
            progress=Progress(to_be_held=to_be_held, held=held, forfeited=forfeited),
        )
        for round_model, to_be_held, held, forfeited in rows
    ]


async def is_round_drawn(session: AsyncSession, round_id: int) -> bool:
    is_drawn = await session.scalars(
        select(exists().where(models.Debate.round_id == round_id)),
    )
    return is_drawn.one()


async def can_add_preliminary_round(session: AsyncSession, tournament_id: int) -> bool:
    is_break_drawn = await is_any_round_drawn(
        session, tournament_id, RoundKind.ELIMINATION
    )
    return not is_break_drawn and not await _is_draw_complete(session, tournament_id)


async def _is_draw_complete(session: AsyncSession, tournament_id: int) -> bool:
    """Say whether every preliminary round of a tournament was drawn in advance."""
    is_drawn = await is_any_round_drawn(session, tournament_id, RoundKind.PRELIMINARY)
    return is_drawn and await is_drawn_in_advance(session, tournament_id)


async def _is_first_missed_by_team(session: AsyncSession, round_id: int) -> bool:
    is_first_missed = await session.scalars(
        select(exists().where(models.TeamWithdrawal.round_id == round_id)),
    )
    return is_first_missed.one()


async def _is_first_missed_round_passed(
    session: AsyncSession,
    round_model: models.Round,
    new_sequence: int,
) -> bool:
    """Say whether a round would move past the first that a team misses, or is it."""
    first, last = sorted([round_model.sequence, new_sequence])
    is_passed = await session.scalars(
        select(
            select(models.TeamWithdrawal.team_id)
            .join(models.Round, models.Round.id == models.TeamWithdrawal.round_id)
            .where(
                models.Round.tournament_id == round_model.tournament_id,
                models.Round.kind == round_model.kind,
                models.Round.sequence.between(first, last),
            )
            .exists(),
        ),
    )
    return is_passed.one()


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


async def is_later_round_drawn(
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
