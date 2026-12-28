from typing import final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.draw_schedule import count_teams_at_start
from tabbit.database.operations.drawn_rounds import is_any_round_drawn
from tabbit.database.operations.formats import list_marks_given
from tabbit.database.operations.formats import new_tournament
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.debating.regulations import Stage
from tabbit.debating.rounds import RoundKind
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitSlugTakenError(TabbitError):
    pass


@final
class TabbitTournamentNotFoundError(TabbitError):
    pass


async def create_tournament(
    session: AsyncSession,
    tournament_create: TournamentCreate,
) -> Tournament:
    """Create a tournament.

    Raises:
        TabbitSlugTakenError: If another tournament has the slug.
    """
    if await get_tournament_by_slug(session, tournament_create.slug) is not None:
        raise TabbitSlugTakenError(f"The slug {tournament_create.slug} is taken.")

    tournament_model = new_tournament(tournament_create.regulations)
    tournament_model.name = tournament_create.name
    tournament_model.abbreviation = tournament_create.abbreviation
    tournament_model.slug = tournament_create.slug
    tournament_model.same_institution_rule = tournament_create.same_institution_rule
    tournament_model.panel_institution_rule = tournament_create.panel_institution_rule
    tournament_model.set_feedback_expectations(tournament_create.feedback_expectations)
    session.add(tournament_model)
    await session.flush()
    return tournament_model.to_schema()


async def get_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> Tournament | None:
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None
    else:
        return tournament_model.to_schema()


async def delete_tournament(
    session: AsyncSession,
    tournament_id: int,
) -> int | None:
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None

    await session.delete(tournament_model)
    await session.flush()
    return tournament_id


async def patch_tournament(
    session: AsyncSession,
    tournament_id: int,
    tournament_patch: TournamentPatch,
) -> Tournament:
    """Patch a tournament, which has to exist.

    Raises:
        TabbitSlugTakenError: If another tournament has the new slug.
        TabbitOtherFormatError: If the regulations are for another format.
        TabbitDrawMethodInUseError: If some preliminary rounds are drawn, and the others
            would be drawn in another way.
        TabbitGivenMarksNotAllowedError: If judges have given marks that would not be on
            the scale.
        TabbitBallotCountInUseError: If an elimination round is drawn, from teams that
            were ranked by how ballots are counted now.
        TabbitBreakRuleInUseError: If an elimination round is drawn, from teams that
            broke by the current rule.
    """
    tournament_model = await session.get_one(models.Tournament, tournament_id)
    if tournament_patch.regulations is not Unset:
        stage = await _get_stage(session, tournament_model)
        tournament_model.change_regulations(tournament_patch.regulations, stage)
    if tournament_patch.slug is not Unset:
        slug_owner = await get_tournament_by_slug(session, tournament_patch.slug)
        if slug_owner is not None and slug_owner.id != tournament_id:
            raise TabbitSlugTakenError(f"The slug {tournament_patch.slug} is taken.")
        tournament_model.slug = tournament_patch.slug
    if tournament_patch.name is not Unset:
        tournament_model.name = tournament_patch.name
    if tournament_patch.abbreviation is not Unset:
        tournament_model.abbreviation = tournament_patch.abbreviation
    if tournament_patch.same_institution_rule is not Unset:
        tournament_model.same_institution_rule = tournament_patch.same_institution_rule
    if tournament_patch.panel_institution_rule is not Unset:
        tournament_model.panel_institution_rule = (
            tournament_patch.panel_institution_rule
        )
    if tournament_patch.feedback_expectations is not Unset:
        tournament_model.set_feedback_expectations(
            tournament_patch.feedback_expectations,
        )

    await session.flush()
    return tournament_model.to_schema()


async def _get_stage(
    session: AsyncSession,
    tournament_model: models.Tournament,
) -> Stage:
    tournament_id = tournament_model.id
    return Stage(
        team_count=await count_teams_at_start(session, tournament_id),
        has_preliminary_draw=await is_any_round_drawn(
            session, tournament_id, RoundKind.PRELIMINARY
        ),
        marks_given=await list_marks_given(
            session, tournament_model.format, tournament_id
        ),
        has_elimination_draw=await is_any_round_drawn(
            session, tournament_id, RoundKind.ELIMINATION
        ),
    )


async def list_tournaments(
    session: AsyncSession,
    *,
    slug: str | None = None,
) -> list[Tournament]:
    """List every tournament, or the one with a slug, in the order they were added."""
    statement = select(models.Tournament).order_by(models.Tournament.id)
    if slug is not None:
        statement = statement.where(models.Tournament.slug == slug)
    tournament_models = await session.scalars(statement)
    return [tournament_model.to_schema() for tournament_model in tournament_models]


async def get_tournament_by_slug(
    session: AsyncSession,
    slug: str,
) -> Tournament | None:
    query = select(models.Tournament).where(models.Tournament.slug == slug)
    result = await session.execute(query)
    tournament_model = result.scalar_one_or_none()
    if tournament_model is None:
        return None
    else:
        return tournament_model.to_schema()
