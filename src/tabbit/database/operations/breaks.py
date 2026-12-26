from collections.abc import Sequence
from typing import assert_never
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.break_category import TabbitBreakDrawnError
from tabbit.database.operations.break_category import get_one_break_category
from tabbit.database.operations.break_category import is_break_drawn
from tabbit.database.operations.break_category import list_break_rounds
from tabbit.database.operations.break_category import select_break_categories
from tabbit.database.operations.round import is_any_preliminary_round_unfinished
from tabbit.database.operations.standings import list_team_standings
from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.breaks import BreakDebate
from tabbit.database.schemas.breaks import EligibleTeam
from tabbit.database.schemas.breaks import MadeBreak
from tabbit.database.schemas.breaks import PlannedCategory
from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.breaks import Contender
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import Prospect
from tabbit.debating.breaks import is_eligible
from tabbit.debating.breaks import prospect_of
from tabbit.debating.elimination import NotReadyToDraw
from tabbit.debating.elimination import ReadyToDraw
from tabbit.debating.elimination import plan_break_round
from tabbit.exceptions import TabbitError


@final
class TabbitPreliminaryRoundUnfinishedError(TabbitError):
    pass


@final
class TabbitEarlierBreakNotMadeError(TabbitError):
    pass


@final
class TabbitTeamInDrawnBreakError(TabbitError):
    def __init__(self, team_ids: set[int]) -> None:
        super().__init__(f"Teams {team_ids} are in a later break that is drawn.")
        self.team_ids = team_ids


async def list_eligible_teams(
    session: AsyncSession,
    category_id: int,
) -> list[EligibleTeam]:
    """List the teams that are eligible for a category, from the best."""
    category = await get_one_break_category(session, category_id)
    prospects = await _list_prospects(session, category)
    standings = await list_team_standings(session, category.tournament_id)
    return [
        EligibleTeam(
            team=entry.team,
            standing=entry.standing,
            prospect=prospects[entry.team.id],
        )
        for entry in standings
        if entry.team.id in prospects
    ]


async def list_contenders(
    session: AsyncSession,
    category_id: int,
) -> list[EligibleTeam]:
    """List the teams that can break in a category, from the best."""
    eligible = await list_eligible_teams(session, category_id)
    return [entry for entry in eligible if entry.prospect == Contender()]


async def _list_prospects(
    session: AsyncSession,
    category: BreakCategory,
) -> dict[int, Prospect]:
    """Say whether each eligible team can break in a category, by team ID."""
    team_models = await session.scalars(
        select(models.Team)
        .where(models.Team.tournament_id == category.tournament_id)
        .options(selectinload(models.Team.speakers).selectinload(models.Speaker.tags)),
    )
    excluded = await session.scalars(
        select(models.ExcludedTeam.team_id).where(
            models.ExcludedTeam.break_category_id == category.id,
        ),
    )
    excluded_ids = set(excluded)
    breaks_earlier = await _list_teams_breaking_earlier(session, category)
    prospects = {}
    for team_model in team_models:
        speaker_tags = [
            {speaker_tag.tag_id for speaker_tag in speaker.tags}
            for speaker in team_model.speakers
        ]
        if is_eligible(category.eligibility, speaker_tags):
            prospects[team_model.id] = prospect_of(
                team_model.id,
                excluded=excluded_ids,
                breaks_earlier=breaks_earlier,
            )
    return prospects


async def get_break(
    session: AsyncSession,
    category_id: int,
) -> BreakNotMade | MadeBreak:
    category = await get_one_break_category(session, category_id)
    breaking_models = await session.scalars(
        select(models.BreakingTeam)
        .where(models.BreakingTeam.break_category_id == category_id)
        .order_by(models.BreakingTeam.seed)
        .options(joinedload(models.BreakingTeam.team)),
    )
    teams = [breaking_model.team.to_schema() for breaking_model in breaking_models]
    if len(teams) == 0:
        return BreakNotMade()

    contenders = await list_contenders(session, category_id)
    made = Break(team_ids=[team.id for team in teams])
    return MadeBreak(
        teams=teams,
        follows_standings=made.follows(_ranks(contenders), category.size.team_count),
    )


async def make_break(
    session: AsyncSession,
    category_id: int,
    team_ids: Sequence[int],
) -> None:
    """Record the teams that break in a category, in place of any recorded before.

    Raises:
        TabbitBreakDrawnError: If a round of the category has debates.
        TabbitPreliminaryRoundUnfinishedError: If a preliminary round has not been
            drawn, or is missing a ballot.
        TabbitEarlierBreakNotMadeError: If the category forbids multiple breaks, and the
            break of an earlier category has not been made.
        TabbitTooFewContendersError: If fewer teams can break than the size of the
            category.
        TabbitBreakNotFromStandingsError: If the teams are not the best that can
            break, from the best.
        TabbitTeamInDrawnBreakError: If a team is in the break of a later category
            that is drawn and forbids multiple breaks.
    """
    category = await get_one_break_category(session, category_id)
    if await is_break_drawn(session, category_id):
        raise TabbitBreakDrawnError
    if await is_any_preliminary_round_unfinished(session, category.tournament_id):
        raise TabbitPreliminaryRoundUnfinishedError
    if await is_waiting_for_earlier_break(session, category):
        raise TabbitEarlierBreakNotMadeError

    contenders = await list_contenders(session, category_id)
    made = Break.make(team_ids, _ranks(contenders), category.size.team_count)
    drawn_later = await _list_teams_drawn_in_later_breaks(session, category)
    in_drawn_break = drawn_later.intersection(made.team_ids)
    if len(in_drawn_break) > 0:
        raise TabbitTeamInDrawnBreakError(in_drawn_break)

    await session.execute(
        delete(models.BreakingTeam).where(
            models.BreakingTeam.break_category_id == category_id,
        ),
    )
    session.add_all(
        models.BreakingTeam(
            break_category_id=category_id,
            seed=seed,
            team_id=team_id,
            tournament_id=category.tournament_id,
        )
        for seed, team_id in enumerate(made.team_ids, start=1)
    )
    await session.flush()


async def is_break_out_of_date(session: AsyncSession, category_id: int) -> bool:
    """Say whether a break that can be made again no longer follows the standings."""
    if await is_break_drawn(session, category_id):
        return False

    made = await get_break(session, category_id)
    match made:
        case MadeBreak(follows_standings=False):
            return True
        case MadeBreak() | BreakNotMade():
            return False
        case _:  # pragma: no cover
            assert_never(made)


async def delete_break(session: AsyncSession, category_id: int) -> None:
    """Delete a category's break.

    Raises:
        TabbitBreakDrawnError: If a round of the category has debates.
    """
    if await is_break_drawn(session, category_id):
        raise TabbitBreakDrawnError

    await session.execute(
        delete(models.BreakingTeam).where(
            models.BreakingTeam.break_category_id == category_id,
        ),
    )


async def list_break_debates_in_round(
    session: AsyncSession,
    round_id: int,
) -> list[BreakDebate]:
    rows = await session.scalars(
        select(models.BreakDebate)
        .join(
            models.BreakCategory,
            models.BreakCategory.id == models.BreakDebate.break_category_id,
        )
        .where(models.BreakDebate.round_id == round_id)
        .order_by(models.BreakCategory.sequence, models.BreakDebate.number),
    )
    return [break_debate.to_schema() for break_debate in rows]


async def list_debate_ids_by_category(
    session: AsyncSession,
    round_id: int,
) -> dict[int, list[int]]:
    """List each category's debates in a round, by sequence and then by number."""
    break_debates = await list_break_debates_in_round(session, round_id)
    debate_ids: dict[int, list[int]] = {}
    for break_debate in break_debates:
        of_category = debate_ids.setdefault(break_debate.break_category_id, [])
        of_category.append(break_debate.debate_id)
    return debate_ids


async def plan_round(session: AsyncSession, round_id: int) -> list[PlannedCategory]:
    """Plan the debates of each category of an undrawn round, in order of sequence."""
    categories = await _list_categories_with_round(session, round_id)
    planned = []
    for category in categories:
        plan = await _plan(session, category, round_id)
        planned.append(PlannedCategory(category=category, plan=plan))
    return planned


async def count_teams_to_draw(session: AsyncSession, round_id: int) -> int:
    """Count the teams that drawing an elimination round would seat, known or not."""
    categories = await _list_categories_with_round(session, round_id)
    teams = 0
    for category in categories:
        rounds = await list_break_rounds(session, category.id)
        round_ids = [round_.id for round_ in rounds]
        teams += category.size.count_teams_in_round(
            chosen_round_count=len(round_ids),
            rounds_before=round_ids.index(round_id),
        )
    return teams


async def _list_categories_with_round(
    session: AsyncSession,
    round_id: int,
) -> list[BreakCategory]:
    category_models = await session.scalars(
        select_break_categories()
        .join(
            models.BreakRound,
            models.BreakRound.break_category_id == models.BreakCategory.id,
        )
        .where(models.BreakRound.round_id == round_id)
        .order_by(models.BreakCategory.sequence),
    )
    return [category_model.to_schema() for category_model in category_models]


async def _plan(
    session: AsyncSession,
    category: BreakCategory,
    round_id: int,
) -> ReadyToDraw | NotReadyToDraw:
    rounds = await list_break_rounds(session, category.id)
    in_order = [round_.id for round_ in rounds]
    earlier = in_order[: in_order.index(round_id)]
    is_waiting = await is_waiting_for_earlier_break(session, category)
    prospects = await _list_prospects(session, category)
    contenders = {
        team_id for team_id, prospect in prospects.items() if prospect == Contender()
    }
    seeded = await session.scalars(
        select(models.BreakingTeam.team_id)
        .where(models.BreakingTeam.break_category_id == category.id)
        .order_by(models.BreakingTeam.seed),
    )
    team_ids = seeded.all()
    advancing: dict[int, list[int]] = {}
    if len(earlier) > 0:
        decided = await session.execute(
            select(models.BreakDebate.number, models.AdvancingTeam.team_id)
            .join(
                models.AdvancingTeam,
                models.AdvancingTeam.debate_id == models.BreakDebate.debate_id,
            )
            .where(
                models.BreakDebate.break_category_id == category.id,
                models.BreakDebate.round_id == earlier[-1],
            )
            .order_by(models.AdvancingTeam.team_id),
        )
        for number, team_id in decided:
            advancing.setdefault(number, []).append(team_id)

    return plan_break_round(
        category.size,
        chosen_round_count=len(in_order),
        rounds_before=len(earlier),
        is_waiting_for_earlier_break=is_waiting,
        made=BreakNotMade() if len(team_ids) == 0 else Break(team_ids),
        contenders=contenders,
        advancing=advancing,
    )


async def _list_teams_breaking_earlier(
    session: AsyncSession,
    category: BreakCategory,
) -> dict[int, int]:
    """Give the earliest category that keeps each team out of this one, by team ID."""
    match category.multiple_breaks:
        case MultipleBreaks.ALLOWED:
            return {}
        case MultipleBreaks.FORBIDDEN:
            rows = await session.execute(
                select(
                    models.BreakingTeam.team_id,
                    models.BreakingTeam.break_category_id,
                )
                .join(
                    models.BreakCategory,
                    models.BreakCategory.id == models.BreakingTeam.break_category_id,
                )
                .where(
                    models.BreakCategory.tournament_id == category.tournament_id,
                    models.BreakCategory.sequence < category.sequence,
                )
                .order_by(models.BreakCategory.sequence),
            )
            earliest = {}
            for team_id, earlier_id in rows:
                earliest.setdefault(team_id, earlier_id)
            return earliest
        case _:  # pragma: no cover
            assert_never(category.multiple_breaks)


async def _list_teams_drawn_in_later_breaks(
    session: AsyncSession,
    category: BreakCategory,
) -> set[int]:
    is_drawn = exists().where(
        models.BreakDebate.break_category_id == models.BreakCategory.id,
    )
    team_ids = await session.scalars(
        select(models.BreakingTeam.team_id)
        .join(
            models.BreakCategory,
            models.BreakCategory.id == models.BreakingTeam.break_category_id,
        )
        .where(
            models.BreakCategory.tournament_id == category.tournament_id,
            models.BreakCategory.sequence > category.sequence,
            models.BreakCategory.multiple_breaks == MultipleBreaks.FORBIDDEN,
            is_drawn,
        ),
    )
    return set(team_ids)


async def list_categories_team_breaks_in(
    session: AsyncSession,
    team_id: int,
) -> list[BreakCategory]:
    category_models = await session.scalars(
        select_break_categories()
        .join(
            models.BreakingTeam,
            models.BreakingTeam.break_category_id == models.BreakCategory.id,
        )
        .where(models.BreakingTeam.team_id == team_id)
        .order_by(models.BreakCategory.sequence),
    )
    return [category_model.to_schema() for category_model in category_models]


async def is_waiting_for_earlier_break(
    session: AsyncSession,
    category: BreakCategory,
) -> bool:
    match category.multiple_breaks:
        case MultipleBreaks.ALLOWED:
            return False
        case MultipleBreaks.FORBIDDEN:
            is_made = exists().where(
                models.BreakingTeam.break_category_id == models.BreakCategory.id,
            )
            is_any_not_made = await session.scalars(
                select(
                    exists().where(
                        models.BreakCategory.tournament_id == category.tournament_id,
                        models.BreakCategory.sequence < category.sequence,
                        ~is_made,
                    ),
                ),
            )
            return is_any_not_made.one()
        case _:  # pragma: no cover
            assert_never(category.multiple_breaks)


def _ranks(contenders: Sequence[EligibleTeam]) -> dict[int, int]:
    return {entry.team.id: entry.standing.rank for entry in contenders}
