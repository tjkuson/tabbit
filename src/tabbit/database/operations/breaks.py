import itertools
import operator
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Sequence
from typing import assert_never
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.break_category import TabbitBreakDrawnError
from tabbit.database.operations.break_category import get_one_break_category
from tabbit.database.operations.break_category import is_break_drawn
from tabbit.database.operations.break_category import list_break_categories
from tabbit.database.operations.break_category import select_break_categories
from tabbit.database.operations.debate import list_elimination_debates
from tabbit.database.operations.round import is_any_preliminary_round_unfinished
from tabbit.database.operations.tab import load_tab
from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.breaks import BreakDebate
from tabbit.database.schemas.breaks import CategoryBreak
from tabbit.database.schemas.breaks import EligibleTeam
from tabbit.database.schemas.breaks import MadeBreak
from tabbit.database.schemas.breaks import OvertakenBreak
from tabbit.database.schemas.breaks import PlannedCategory
from tabbit.debating.breaks import Break
from tabbit.debating.breaks import BreakNotMade
from tabbit.debating.breaks import BreakProposal
from tabbit.debating.breaks import BreakStandings
from tabbit.debating.breaks import Contender
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import RankedContender
from tabbit.debating.breaks import UndecidedTies
from tabbit.debating.breaks import Withdrew
from tabbit.debating.breaks import prospect_of
from tabbit.debating.elimination import NotReadyToDraw
from tabbit.debating.elimination import ReadyToDraw
from tabbit.debating.elimination import plan_break_round
from tabbit.debating.formats import Prospect
from tabbit.debating.formats import RuledOut
from tabbit.debating.formats import Tab
from tabbit.debating.results import Undecided
from tabbit.debating.standings import TeamStanding
from tabbit.debating.teams import TeamKind
from tabbit.exceptions import TabbitError


@final
class TabbitPreliminaryRoundUnfinishedError(TabbitError):
    pass


@final
class TabbitEarlierBreakNotMadeError(TabbitError):
    pass


@final
class TabbitBreakProposalOutOfDateError(TabbitError):
    """`proposal` is what the standings give now."""

    def __init__(self, proposal: BreakProposal) -> None:
        super().__init__("The standings give another break by now.")
        self.proposal = proposal


@final
class TabbitTeamInDrawnBreakError(TabbitError):
    def __init__(self, team_ids: set[int]) -> None:
        super().__init__(f"Teams {team_ids} are in a later break that is drawn.")
        self.team_ids = team_ids


async def load_category_break(session: AsyncSession, category_id: int) -> CategoryBreak:
    category = await get_one_break_category(session, category_id)
    tab = await load_tab(session, category.tournament_id)
    prospects = await _list_prospects(session, category, tab)
    standings = _rank_eligible(tab, prospects)
    break_standings = await _load_break_standings(session, category, tab, prospects)
    made = await _get_break(session, category.id)
    match made:
        case Break():
            category_break = MadeBreak(made, break_standings.is_followed_by(made))
        case BreakNotMade():
            category_break = made
        case _:  # pragma: no cover
            assert_never(made)
    team_models = await session.scalars(
        select(models.Team).where(models.Team.tournament_id == category.tournament_id),
    )
    teams = {team_model.id: team_model.to_schema() for team_model in team_models}
    return CategoryBreak(
        eligible=[
            EligibleTeam(
                team=teams[standing.team_id],
                standing=standing,
                prospect=prospects[standing.team_id],
            )
            for standing in standings
        ],
        made=category_break,
    )


async def _load_break_standings(
    session: AsyncSession,
    category: BreakCategory,
    tab: Tab,
    prospects: Mapping[int, Prospect],
) -> BreakStandings:
    tournament_model = await session.get_one(models.Tournament, category.tournament_id)
    return BreakStandings(
        contenders=_list_contenders(tab, prospects, _rank_eligible(tab, prospects)),
        rule=tournament_model.regulations().break_rule,
        size=category.bracket.team_count,
    )


def _rank_eligible(tab: Tab, prospects: Mapping[int, Prospect]) -> list[TeamStanding]:
    contending = {
        team_id for team_id, prospect in prospects.items() if prospect == Contender()
    }
    return [
        standing
        for standing in tab.rank_teams(contending)
        if standing.team_id in prospects
    ]


def _list_contenders(
    tab: Tab,
    prospects: Mapping[int, Prospect],
    standings: Iterable[TeamStanding],
) -> list[RankedContender]:
    """List the teams that can break, from the best."""
    return [
        RankedContender(
            team_id=standing.team_id,
            rank=standing.rank,
            points=standing.record.points,
            institution_id=tab.entrants[standing.team_id].institution_id,
        )
        for standing in standings
        if prospects[standing.team_id] == Contender()
    ]


async def _list_prospects(
    session: AsyncSession,
    category: BreakCategory,
    tab: Tab,
) -> dict[int, Prospect]:
    team_models = await session.scalars(
        select(models.Team)
        .where(
            models.Team.tournament_id == category.tournament_id,
            models.Team.kind == TeamKind.COMPETING,
        )
        .options(selectinload(models.Team.speakers).selectinload(models.Speaker.tags)),
    )
    breaks_earlier = await _list_teams_breaking_earlier(session, category)
    ruled_out = await _rule_out_teams(session, category.tournament_id, tab)
    prospects = {}
    for team_model in team_models:
        speaker_tags = [
            {speaker_tag.tag_id for speaker_tag in speaker.tags}
            for speaker in team_model.speakers
        ]
        if category.eligibility.is_met_by(speaker_tags):
            prospects[team_model.id] = prospect_of(
                team_model.id,
                excluded=category.excluded_team_ids,
                ruled_out=ruled_out,
                breaks_earlier=breaks_earlier,
            )
    return prospects


async def _rule_out_teams(
    session: AsyncSession,
    tournament_id: int,
    tab: Tab,
) -> dict[int, RuledOut | Withdrew]:
    """Give the teams that their preliminary rounds keep from breaking, and why."""
    withdrawn = await session.scalars(
        select(models.TeamWithdrawal.team_id).where(
            models.TeamWithdrawal.tournament_id == tournament_id,
        ),
    )
    return {**tab.rule_out_teams(), **dict.fromkeys(withdrawn, Withdrew())}


async def propose_break(
    session: AsyncSession,
    category_id: int,
    choices: Sequence[Sequence[int]],
) -> BreakProposal:
    """Work out who breaks in a category, without making the break.

    Each choice is an order for some level teams.

    Raises:
        TabbitPreliminaryRoundUnfinishedError: If a preliminary round has not been
            drawn, or is missing a result.
        TabbitEarlierBreakNotMadeError: If the category forbids multiple breaks, and the
            break of an earlier category has not been made.
        TabbitTooFewContendersError: If fewer teams can break than the size of the
            category.
    """
    category = await get_one_break_category(session, category_id)
    if await is_any_preliminary_round_unfinished(session, category.tournament_id):
        raise TabbitPreliminaryRoundUnfinishedError
    if await is_waiting_for_earlier_break(session, category):
        raise TabbitEarlierBreakNotMadeError

    tab = await load_tab(session, category.tournament_id)
    prospects = await _list_prospects(session, category, tab)
    break_standings = await _load_break_standings(session, category, tab, prospects)
    return break_standings.propose(choices)


async def make_break(
    session: AsyncSession,
    category_id: int,
    *,
    team_ids: Sequence[int],
    ties: Sequence[Sequence[int]],
) -> None:
    """Record who breaks in a category, in place of any break made before.

    `team_ids` is who was proposed when the tab director put the teams of each tie in
    an order.

    Raises:
        TabbitBreakDrawnError: If a round of the category has debates.
        TabbitBreakProposalOutOfDateError: If another break is proposed by now.
        TabbitTeamInDrawnBreakError: If a team is in the break of a later category
            that is drawn and forbids multiple breaks.

    Also raises whatever `propose_break` does.
    """
    if await is_break_drawn(session, category_id):
        raise TabbitBreakDrawnError
    proposal = await propose_break(session, category_id, ties)
    match proposal:
        case UndecidedTies():
            raise TabbitBreakProposalOutOfDateError(proposal)
        case Break():
            if [*proposal.team_ids] != [*team_ids]:
                raise TabbitBreakProposalOutOfDateError(proposal)
        case _:  # pragma: no cover
            assert_never(proposal)

    category = await get_one_break_category(session, category_id)
    drawn_later = await _list_teams_drawn_in_later_breaks(session, category)
    in_drawn_break = drawn_later.intersection(team_ids)
    if len(in_drawn_break) > 0:
        raise TabbitTeamInDrawnBreakError(in_drawn_break)

    await _delete_break(session, category_id)
    session.add_all(
        models.BreakingTeam(
            break_category_id=category_id,
            seed=seed,
            team_id=team_id,
            tournament_id=category.tournament_id,
        )
        for seed, team_id in enumerate(proposal.team_ids, start=1)
    )
    session.add_all(
        models.PassedOverTeam(
            break_category_id=category_id,
            place=place,
            team_id=team_id,
            tournament_id=category.tournament_id,
        )
        for place, team_id in enumerate(proposal.passed_over_ids, start=1)
    )
    session.add_all(
        models.TiedTeam(
            break_category_id=category_id,
            tie_number=number,
            place=place,
            team_id=team_id,
            tournament_id=category.tournament_id,
        )
        for number, tie in enumerate(proposal.ties, start=1)
        for place, team_id in enumerate(tie, start=1)
    )
    await session.flush()


async def list_overtaken_breaks(
    session: AsyncSession,
    round_id: int,
) -> list[OvertakenBreak]:
    """List the breaks that drawing a round relies on and that should be made again.

    Those are the breaks of its categories, and of every earlier category that keeps
    teams out of one of them. Once a category is drawn, its break stands.
    """
    round_model = await session.get_one(models.Round, round_id)
    undrawn = [
        category
        for category in await list_break_categories(session, round_model.tournament_id)
        if not await is_break_drawn(session, category.id)
    ]
    to_draw = [category for category in undrawn if round_id in category.round_ids]
    last_to_forbid = max(
        (
            category.sequence
            for category in to_draw
            if category.multiple_breaks == MultipleBreaks.FORBIDDEN
        ),
        default=0,
    )
    tab = await load_tab(session, round_model.tournament_id)
    overtaken = []
    for category in undrawn:
        if category in to_draw or category.sequence < last_to_forbid:
            made = await _get_break(session, category.id)
            prospects = await _list_prospects(session, category, tab)
            break_standings = await _load_break_standings(
                session,
                category,
                tab,
                prospects,
            )
            if isinstance(made, Break) and not break_standings.is_followed_by(made):
                overtaken.append(OvertakenBreak(category, made))
    return overtaken


async def delete_break(session: AsyncSession, category_id: int) -> None:
    """Delete a category's break.

    Raises:
        TabbitBreakDrawnError: If a round of the category has debates.
    """
    if await is_break_drawn(session, category_id):
        raise TabbitBreakDrawnError

    await _delete_break(session, category_id)


async def _delete_break(session: AsyncSession, category_id: int) -> None:
    for table in (models.BreakingTeam, models.PassedOverTeam, models.TiedTeam):
        await session.execute(
            delete(table).where(table.break_category_id == category_id),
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


async def plan_round(session: AsyncSession, round_id: int) -> list[PlannedCategory]:
    """Plan the debates of each category of an undrawn round, in order of sequence."""
    round_model = await session.get_one(models.Round, round_id)
    categories = await _list_categories_with_round(session, round_id)
    tab = await load_tab(session, round_model.tournament_id)
    planned = []
    for category in categories:
        plan = await _plan(session, category, tab, round_id)
        planned.append(PlannedCategory(category=category, plan=plan))
    return planned


async def count_teams_to_draw(session: AsyncSession, round_id: int) -> int:
    """Count the teams that drawing an elimination round would include, known or not."""
    categories = await _list_categories_with_round(session, round_id)
    teams = 0
    for category in categories:
        teams += category.bracket.count_teams_in_round(
            chosen_round_count=len(category.round_ids),
            rounds_before=category.round_ids.index(round_id),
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
    tab: Tab,
    round_id: int,
) -> ReadyToDraw | NotReadyToDraw:
    earlier = category.round_ids[: category.round_ids.index(round_id)]
    is_waiting = await is_waiting_for_earlier_break(session, category)
    prospects = await _list_prospects(session, category, tab)
    contenders = {
        team_id for team_id, prospect in prospects.items() if prospect == Contender()
    }
    advancing = {}
    if len(earlier) > 0:
        previous = await list_elimination_debates(session, category.id, earlier[-1])
        advancing = {
            number: sorted(debate.advancing_team_ids())
            for number, debate in previous.items()
            if debate.outcome is not Undecided
        }

    return plan_break_round(
        category.bracket,
        chosen_round_count=len(category.round_ids),
        rounds_before=len(earlier),
        is_waiting_for_earlier_break=is_waiting,
        made=await _get_break(session, category.id),
        contenders=contenders,
        advancing=advancing,
    )


async def _get_break(session: AsyncSession, category_id: int) -> Break | BreakNotMade:
    breaking_ids = await session.scalars(
        select(models.BreakingTeam.team_id)
        .where(models.BreakingTeam.break_category_id == category_id)
        .order_by(models.BreakingTeam.seed),
    )
    passed_over_ids = await session.scalars(
        select(models.PassedOverTeam.team_id)
        .where(models.PassedOverTeam.break_category_id == category_id)
        .order_by(models.PassedOverTeam.place),
    )
    tied = await session.scalars(
        select(models.TiedTeam)
        .where(models.TiedTeam.break_category_id == category_id)
        .order_by(models.TiedTeam.tie_number, models.TiedTeam.place),
    )
    team_ids = breaking_ids.all()
    if len(team_ids) == 0:
        return BreakNotMade()
    else:
        by_tie = itertools.groupby(tied, key=operator.attrgetter("tie_number"))
        return Break(
            team_ids=team_ids,
            passed_over_ids=passed_over_ids.all(),
            ties=[[team.team_id for team in tie] for _, tie in by_tie],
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
