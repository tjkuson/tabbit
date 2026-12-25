from typing import assert_never
from typing import final

from sqlalchemy import Select
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from tabbit.database import models
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.tag import TabbitTagsNotFoundError
from tabbit.database.operations.team import TabbitTeamNotFoundError
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.break_category import BreakCategoryCreate
from tabbit.database.schemas.break_category import BreakCategoryPatch
from tabbit.database.schemas.break_category import ListBreakCategoriesQuery
from tabbit.database.schemas.round import Round
from tabbit.database.schemas.team import Team
from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import EveryTeam
from tabbit.debating.breaks import TagRule
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitBreakCategoryNameTakenError(TabbitError):
    pass


@final
class TabbitBreakCategorySequenceTakenError(TabbitError):
    pass


@final
class TabbitBreakMadeError(TabbitError):
    pass


@final
class TabbitBreakDrawnError(TabbitError):
    pass


@final
class TabbitRoundsNotFoundError(TabbitError):
    def __init__(self, round_ids: set[int]) -> None:
        super().__init__(f"Rounds {round_ids} are not elimination rounds.")
        self.round_ids = round_ids


async def create_break_category(
    session: AsyncSession,
    category_create: BreakCategoryCreate,
) -> BreakCategory:
    """Create a break category.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitBreakCategoryNameTakenError: If another category in the tournament has
            the name.
        TabbitBreakCategorySequenceTakenError: If another category in the tournament
            has the sequence.
        TabbitTagsNotFoundError: If a tag is not in the tournament.
    """
    tournament_id = category_create.tournament_id
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    if await _is_name_taken(session, tournament_id, category_create.name):
        raise TabbitBreakCategoryNameTakenError
    if await _is_sequence_taken(session, tournament_id, category_create.sequence):
        raise TabbitBreakCategorySequenceTakenError
    await _check_tags(session, tournament_id, category_create.eligibility)

    category_model = models.BreakCategory(
        tournament_id=tournament_id,
        name=category_create.name,
        sequence=category_create.sequence,
        size=category_create.size.team_count,
        multiple_breaks=category_create.multiple_breaks,
    )
    session.add(category_model)
    await session.flush()
    await _set_eligibility(session, category_model, category_create.eligibility)
    return await get_one_break_category(session, category_model.id)


async def get_break_category(
    session: AsyncSession,
    category_id: int,
) -> BreakCategory | None:
    category_models = await session.scalars(
        select_break_categories().where(models.BreakCategory.id == category_id),
    )
    category_model = category_models.one_or_none()
    if category_model is None:
        return None

    return category_model.to_schema()


async def get_one_break_category(
    session: AsyncSession,
    category_id: int,
) -> BreakCategory:
    """Get a break category that is known to exist."""
    category_models = await session.scalars(
        select_break_categories().where(models.BreakCategory.id == category_id),
    )
    return category_models.one().to_schema()


async def list_break_categories(
    session: AsyncSession,
    list_categories_query: ListBreakCategoriesQuery,
) -> list[BreakCategory]:
    query = (
        select_break_categories()
        .order_by(models.BreakCategory.tournament_id, models.BreakCategory.sequence)
        .offset(list_categories_query.offset)
        .limit(list_categories_query.limit)
    )
    if list_categories_query.tournament_id is not None:
        query = query.filter(
            models.BreakCategory.tournament_id == list_categories_query.tournament_id,
        )

    category_models = await session.scalars(query)
    return [category_model.to_schema() for category_model in category_models]


async def list_break_categories_in_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> list[BreakCategory]:
    category_models = await session.scalars(
        select_break_categories()
        .where(models.BreakCategory.tournament_id == tournament_id)
        .order_by(models.BreakCategory.sequence),
    )
    return [category_model.to_schema() for category_model in category_models]


async def patch_break_category(
    session: AsyncSession,
    category_id: int,
    category_patch: BreakCategoryPatch,
) -> BreakCategory | None:
    """Patch a break category.

    Raises:
        TabbitBreakCategoryNameTakenError: If another category in the tournament has
            the new name.
        TabbitBreakCategorySequenceTakenError: If another category in the tournament
            has the new sequence.
        TabbitBreakMadeError: If the size would change and the break has been made.
        TabbitTagsNotFoundError: If a tag is not in the tournament.
    """
    category_model = await session.get(models.BreakCategory, category_id)
    if category_model is None:
        return None

    tournament_id = category_model.tournament_id
    name = category_model.name if category_patch.name is Unset else category_patch.name
    sequence = (
        category_model.sequence
        if category_patch.sequence is Unset
        else category_patch.sequence
    )
    size = (
        category_model.size
        if category_patch.size is Unset
        else category_patch.size.team_count
    )
    is_renamed = name != category_model.name
    is_moved = sequence != category_model.sequence
    is_resized = size != category_model.size
    if is_renamed and await _is_name_taken(session, tournament_id, name):
        raise TabbitBreakCategoryNameTakenError
    if is_moved and await _is_sequence_taken(session, tournament_id, sequence):
        raise TabbitBreakCategorySequenceTakenError
    if is_resized and await is_break_made(session, category_id):
        raise TabbitBreakMadeError
    if category_patch.eligibility is not Unset:
        await _check_tags(session, tournament_id, category_patch.eligibility)

    category_model.name = name
    category_model.sequence = sequence
    category_model.size = size
    if category_patch.multiple_breaks is not Unset:
        category_model.multiple_breaks = category_patch.multiple_breaks
    await session.flush()
    if category_patch.eligibility is not Unset:
        await _set_eligibility(session, category_model, category_patch.eligibility)
    return await get_one_break_category(session, category_id)


async def delete_break_category(
    session: AsyncSession,
    category_id: int,
) -> int | None:
    """Delete a break category and its break.

    Raises:
        TabbitBreakDrawnError: If a round of the category has debates.
    """
    if await is_break_drawn(session, category_id):
        raise TabbitBreakDrawnError

    return await session.scalar(
        delete(models.BreakCategory)
        .where(models.BreakCategory.id == category_id)
        .returning(models.BreakCategory.id),
    )


async def exclude_team(
    session: AsyncSession,
    category_id: int,
    team_id: int,
) -> int | None:
    """Exclude a team from a break.

    Raises:
        TabbitTeamNotFoundError: If the team is not in the category's tournament.
    """
    category_model = await session.get(models.BreakCategory, category_id)
    if category_model is None:
        return None
    team_model = await session.get(models.Team, team_id)
    if team_model is None or team_model.tournament_id != category_model.tournament_id:
        raise TabbitTeamNotFoundError

    await session.execute(
        insert(models.ExcludedTeam)
        .values(
            break_category_id=category_id,
            team_id=team_id,
            tournament_id=category_model.tournament_id,
        )
        .on_conflict_do_nothing(),
    )
    return category_id


async def is_team_excluded(
    session: AsyncSession,
    category_id: int,
    team_id: int,
) -> bool:
    is_excluded = await session.scalars(
        select(
            exists().where(
                models.ExcludedTeam.break_category_id == category_id,
                models.ExcludedTeam.team_id == team_id,
            ),
        ),
    )
    return is_excluded.one()


async def include_team(
    session: AsyncSession,
    category_id: int,
    team_id: int,
) -> int | None:
    return await session.scalar(
        delete(models.ExcludedTeam)
        .where(
            models.ExcludedTeam.break_category_id == category_id,
            models.ExcludedTeam.team_id == team_id,
        )
        .returning(models.ExcludedTeam.break_category_id),
    )


async def list_excluded_teams(session: AsyncSession, category_id: int) -> list[Team]:
    team_models = await session.scalars(
        select(models.Team)
        .join(models.ExcludedTeam)
        .where(models.ExcludedTeam.break_category_id == category_id)
        .order_by(func.lower(models.Team.name), models.Team.id),
    )
    return [team_model.to_schema() for team_model in team_models]


async def list_break_rounds(session: AsyncSession, category_id: int) -> list[Round]:
    round_models = await session.scalars(
        select(models.Round)
        .join(
            models.BreakRound,
            models.BreakRound.round_id == models.Round.id,
        )
        .where(models.BreakRound.break_category_id == category_id)
        .order_by(models.Round.sequence),
    )
    return [round_model.to_schema() for round_model in round_models]


async def set_break_rounds(
    session: AsyncSession,
    category_id: int,
    round_ids: set[int],
) -> int | None:
    """Choose the rounds that a category's teams debate in, in place of any before.

    Raises:
        TabbitRoundsNotFoundError: If a round is not an elimination round of the
            category's tournament.
        TabbitBreakDrawnError: If the category has debates, and would not keep its
            drawn rounds first or its number of rounds.
        TabbitRoundDrawnError: If a round has the debates of other categories.
    """
    category = await get_break_category(session, category_id)
    if category is None:
        return None

    chosen = await session.scalars(
        select(models.Round.id)
        .where(
            models.Round.id.in_(round_ids),
            models.Round.tournament_id == category.tournament_id,
            models.Round.kind == RoundKind.ELIMINATION,
        )
        .order_by(models.Round.sequence),
    )
    chosen_ids = chosen.all()
    missing_ids = round_ids - set(chosen_ids)
    if missing_ids != set():
        raise TabbitRoundsNotFoundError(missing_ids)
    drawn = await session.scalars(
        select(models.Round.id)
        .where(
            exists().where(
                models.BreakDebate.break_category_id == category_id,
                models.BreakDebate.round_id == models.Round.id,
            ),
        )
        .order_by(models.Round.sequence),
    )
    drawn_ids = drawn.all()
    is_drawn = len(drawn_ids) > 0
    keeps_drawn_rounds_first = chosen_ids[: len(drawn_ids)] == drawn_ids
    keeps_round_count = len(chosen_ids) == len(category.size.rounds())
    if is_drawn and not (keeps_drawn_rounds_first and keeps_round_count):
        raise TabbitBreakDrawnError
    is_any_other_drawn = await session.scalars(
        select(
            exists().where(
                models.Debate.round_id.in_(round_ids),
                models.Debate.round_id.not_in(drawn_ids),
            ),
        ),
    )
    if is_any_other_drawn.one():
        raise TabbitRoundDrawnError

    await session.execute(
        delete(models.BreakRound).where(
            models.BreakRound.break_category_id == category_id,
            models.BreakRound.round_id.not_in(round_ids),
        ),
    )
    kept_ids = await session.scalars(
        select(models.BreakRound.round_id).where(
            models.BreakRound.break_category_id == category_id,
        ),
    )
    session.add_all(
        models.BreakRound(
            break_category_id=category_id,
            round_id=round_id,
            tournament_id=category.tournament_id,
            round_kind=RoundKind.ELIMINATION,
        )
        for round_id in round_ids - set(kept_ids)
    )
    await session.flush()
    return category_id


async def is_break_made(session: AsyncSession, category_id: int) -> bool:
    is_made = await session.scalars(
        select(exists().where(models.BreakingTeam.break_category_id == category_id)),
    )
    return is_made.one()


async def is_break_drawn(session: AsyncSession, category_id: int) -> bool:
    is_drawn = await session.scalars(
        select(exists().where(models.BreakDebate.break_category_id == category_id)),
    )
    return is_drawn.one()


def select_break_categories() -> Select[models.BreakCategory]:
    """Select break categories with their rules, as the rules are now."""
    tag_rule = joinedload(models.BreakCategory.tag_rule)
    return (
        select(models.BreakCategory)
        .options(tag_rule.selectinload(models.BreakCategoryTagRule.tags))
        .execution_options(populate_existing=True)
    )


async def _check_tags(
    session: AsyncSession,
    tournament_id: int,
    eligibility: Eligibility,
) -> None:
    match eligibility:
        case EveryTeam():
            tag_ids = frozenset()
        case TagRule():
            tag_ids = eligibility.tag_ids
        case _:  # pragma: no cover
            assert_never(eligibility)
    found_ids = await session.scalars(
        select(models.Tag.id).where(
            models.Tag.id.in_(tag_ids),
            models.Tag.tournament_id == tournament_id,
        ),
    )
    missing_ids = set(tag_ids).difference(found_ids)
    if missing_ids != set():
        raise TabbitTagsNotFoundError(missing_ids)


async def _set_eligibility(
    session: AsyncSession,
    category_model: models.BreakCategory,
    eligibility: Eligibility,
) -> None:
    await session.execute(
        delete(models.BreakCategoryTagRule).where(
            models.BreakCategoryTagRule.break_category_id == category_model.id,
        ),
    )
    match eligibility:
        case EveryTeam():
            return
        case TagRule():
            session.add(
                models.BreakCategoryTagRule(
                    break_category_id=category_model.id,
                    speakers=eligibility.speakers,
                ),
            )
            await session.flush()
            session.add_all(
                models.BreakCategoryTag(
                    break_category_id=category_model.id,
                    tag_id=tag_id,
                    tournament_id=category_model.tournament_id,
                )
                for tag_id in eligibility.tag_ids
            )
            await session.flush()
        case _:  # pragma: no cover
            assert_never(eligibility)


async def _is_name_taken(
    session: AsyncSession,
    tournament_id: int,
    name: str,
) -> bool:
    is_taken = await session.scalars(
        select(
            exists().where(
                models.BreakCategory.tournament_id == tournament_id,
                models.BreakCategory.name == name,
            ),
        ),
    )
    return is_taken.one()


async def _is_sequence_taken(
    session: AsyncSession,
    tournament_id: int,
    sequence: int,
) -> bool:
    is_taken = await session.scalars(
        select(
            exists().where(
                models.BreakCategory.tournament_id == tournament_id,
                models.BreakCategory.sequence == sequence,
            ),
        ),
    )
    return is_taken.one()
