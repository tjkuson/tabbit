from typing import assert_never
from typing import final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.wsdc import check_regulations
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.debating.formats import Regulations
from tabbit.exceptions import TabbitError
from tabbit.sentinel import Unset


@final
class TabbitSlugTakenError(TabbitError):
    pass


@final
class TabbitTournamentNotFoundError(TabbitError):
    pass


@final
class TabbitSettingNotInFormatError(TabbitError):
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

    tournament_model = _new_model(tournament_create.regulations)
    tournament_model.name = tournament_create.name
    tournament_model.abbreviation = tournament_create.abbreviation
    tournament_model.slug = tournament_create.slug
    tournament_model.same_institution_rule = tournament_create.same_institution_rule
    tournament_model.panel_institution_rule = tournament_create.panel_institution_rule
    tournament_model.set_feedback_expectations(tournament_create.feedback_expectations)
    session.add(tournament_model)
    await session.flush()
    return tournament_model.to_schema()


def _new_model(regulations: Regulations) -> models.Tournament:
    match regulations:
        case british_parliamentary.Regulations():
            return models.BritishParliamentaryTournament()
        case wsdc.Regulations():
            return models.WsdcTournament(
                draw_method=regulations.draw_method,
                ballot_count=regulations.ballot_count,
            )
        case _:  # pragma: no cover
            assert_never(regulations)


async def _change_regulations(
    session: AsyncSession,
    tournament_model: models.Tournament,
    draw_method: wsdc.DrawMethod | Unset,
    ballot_count: wsdc.BallotCount | Unset,
) -> None:
    if draw_method is Unset and ballot_count is Unset:
        return
    if not isinstance(tournament_model, models.WsdcTournament):
        raise TabbitSettingNotInFormatError

    current = tournament_model.regulations()
    regulations = wsdc.Regulations(
        draw_method=current.draw_method if draw_method is Unset else draw_method,
        ballot_count=current.ballot_count if ballot_count is Unset else ballot_count,
    )
    await check_regulations(session, tournament_model.id, regulations)
    tournament_model.draw_method = regulations.draw_method
    tournament_model.ballot_count = regulations.ballot_count
    await session.flush()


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
) -> Tournament | None:
    """Patch a tournament.

    Raises:
        TabbitSlugTakenError: If another tournament has the new slug.
        TabbitSettingNotInFormatError: If the format does not have one of the settings.
        TabbitDrawMethodInUseError: If a preliminary round is drawn, and the others
            would be drawn in another way.
        TabbitBallotCountInUseError: If an elimination round is drawn, from teams that
            were ranked by how ballots are counted now.
    """
    tournament_model = await session.get(models.Tournament, tournament_id)
    if tournament_model is None:
        return None

    await _change_regulations(
        session,
        tournament_model,
        tournament_patch.draw_method,
        tournament_patch.ballot_count,
    )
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
