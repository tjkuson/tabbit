from collections.abc import Collection
from typing import assert_never
from typing import final

from sqlalchemy import Select
from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import selectinload

from tabbit.database import models
from tabbit.database.operations.round import TabbitRoundDrawnError
from tabbit.database.operations.tag import check_tags
from tabbit.database.operations.team import check_teams
from tabbit.database.operations.tournament import TabbitTournamentNotFoundError
from tabbit.database.schemas.break_category import BreakCategory
from tabbit.database.schemas.break_category import BreakCategoryCreate
from tabbit.database.schemas.break_category import BreakCategoryPatch
from tabbit.debating.breaks import Eligibility
from tabbit.debating.breaks import EveryTeam
from tabbit.debating.breaks import TagRule
from tabbit.debating.elimination import Bracket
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
    def __init__(self, round_ids: Collection[int]) -> None:
        super().__init__(f"Rounds {round_ids} are not elimination rounds.")
        self.round_ids = round_ids


async def create_break_category(
    session: AsyncSession,
    category_create: BreakCategoryCreate,
) -> BreakCategory:
    """Create a break category.

    Raises:
        TabbitTournamentNotFoundError: If the tournament does not exist.
        TabbitBreakSizeError: If the tournament's format has no break of the size.
        TabbitBreakCategoryNameTakenError: If another category in the tournament has
            the name.
        TabbitBreakCategorySequenceTakenError: If another category in the tournament
            has the sequence.
        TabbitTagsNotFoundError: If a tag is not in the tournament.
        TabbitTeamsNotFoundError: If an excluded team is not in the tournament.
        TabbitRoundsNotFoundError: If a round is not an elimination round of the
            tournament.
        TabbitRoundDrawnError: If a round has the debates of other categories.
    """
    tournament_id = category_create.tournament_id
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        raise TabbitTournamentNotFoundError
    bracket = Bracket.of(
        tournament_model.format.rules.bracket_kind,
        category_create.size,
    )
    if await _is_name_taken(session, tournament_id, category_create.name):
        raise TabbitBreakCategoryNameTakenError
    if await _is_sequence_taken(session, tournament_id, category_create.sequence):
        raise TabbitBreakCategorySequenceTakenError
    await check_tags(session, tournament_id, category_create.eligibility.tag_ids)
    await check_teams(session, tournament_id, category_create.excluded_team_ids)

    category_model = models.BreakCategory(
        tournament_id=tournament_id,
        name=category_create.name,
        sequence=category_create.sequence,
        size=bracket.team_count,
        multiple_breaks=category_create.multiple_breaks,
    )
    async with session.begin_nested():
        session.add(category_model)
        await session.flush()
        await _set_eligibility(session, category_model, category_create.eligibility)
        await _set_excluded_teams(
            session,
            category_model,
            category_create.excluded_team_ids,
        )
        await _set_rounds(
            session,
            category_model,
            category_create.round_ids,
            round_count=len(bracket.rounds),
        )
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
        TabbitBreakSizeError: If the tournament's format has no break of the new size.
        TabbitBreakCategoryNameTakenError: If another category in the tournament has
            the new name.
        TabbitBreakCategorySequenceTakenError: If another category in the tournament
            has the new sequence.
        TabbitBreakMadeError: If the size would change and the break has been made.
        TabbitTagsNotFoundError: If a tag is not in the tournament.
        TabbitTeamsNotFoundError: If an excluded team is not in the tournament.
        TabbitRoundsNotFoundError: If a round is not an elimination round of the
            tournament.
        TabbitBreakDrawnError: If the category has debates, and would not keep its
            drawn rounds first or its number of rounds.
        TabbitRoundDrawnError: If a round has the debates of other categories.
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
    size = category_model.size if category_patch.size is Unset else category_patch.size
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    bracket = Bracket.of(tournament_model.format.rules.bracket_kind, size)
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
        await check_tags(session, tournament_id, category_patch.eligibility.tag_ids)
    if category_patch.excluded_team_ids is not Unset:
        await check_teams(session, tournament_id, category_patch.excluded_team_ids)
    if category_patch.round_ids is not Unset:
        await _set_rounds(
            session,
            category_model,
            category_patch.round_ids,
            round_count=len(bracket.rounds),
        )

    category_model.name = name
    category_model.sequence = sequence
    category_model.size = bracket.team_count
    if category_patch.multiple_breaks is not Unset:
        category_model.multiple_breaks = category_patch.multiple_breaks
    await session.flush()
    if category_patch.eligibility is not Unset:
        await _set_eligibility(session, category_model, category_patch.eligibility)
    if category_patch.excluded_team_ids is not Unset:
        await _set_excluded_teams(
            session,
            category_model,
            category_patch.excluded_team_ids,
        )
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
        .options(
            tag_rule.selectinload(models.BreakCategoryTagRule.tags),
            selectinload(models.BreakCategory.rounds),
            selectinload(models.BreakCategory.excluded_teams),
            joinedload(models.BreakCategory.tournament),
        )
        .execution_options(populate_existing=True)
    )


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


async def _set_excluded_teams(
    session: AsyncSession,
    category_model: models.BreakCategory,
    team_ids: frozenset[int],
) -> None:
    await session.execute(
        delete(models.ExcludedTeam).where(
            models.ExcludedTeam.break_category_id == category_model.id,
        ),
    )
    session.add_all(
        models.ExcludedTeam(
            break_category_id=category_model.id,
            team_id=team_id,
            tournament_id=category_model.tournament_id,
        )
        for team_id in team_ids
    )
    await session.flush()


async def _set_rounds(
    session: AsyncSession,
    category_model: models.BreakCategory,
    round_ids: frozenset[int],
    *,
    round_count: int,
) -> None:
    """Choose the rounds that a category's teams debate in, in place of any before.

    Raises:
        TabbitRoundsNotFoundError: If a round is not an elimination round of the
            category's tournament.
        TabbitBreakDrawnError: If the category has debates, and would not keep its
            drawn rounds first or its number of rounds.
        TabbitRoundDrawnError: If a round has the debates of other categories.
    """
    category_id = category_model.id
    chosen = await session.scalars(
        select(models.Round.id)
        .where(
            models.Round.id.in_(round_ids),
            models.Round.tournament_id == category_model.tournament_id,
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
    keeps_round_count = len(chosen_ids) == round_count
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
            tournament_id=category_model.tournament_id,
            round_kind=RoundKind.ELIMINATION,
        )
        for round_id in round_ids - set(kept_ids)
    )
    await session.flush()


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
