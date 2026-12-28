from sqlalchemy import func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.round import TabbitRoundNotFoundError
from tabbit.database.operations.round import round_order
from tabbit.database.schemas.motion import ListMotionsQuery
from tabbit.database.schemas.motion import Motion
from tabbit.database.schemas.motion import MotionCreate
from tabbit.database.schemas.motion import MotionPatch
from tabbit.sentinel import Unset


async def create_motion(
    session: AsyncSession,
    motion_create: MotionCreate,
) -> Motion:
    """Create a motion.

    Raises:
        TabbitRoundNotFoundError: If the round does not exist.
    """
    round_model = await session.get(models.Round, motion_create.round_id)
    if round_model is None:
        raise TabbitRoundNotFoundError

    motion = models.Motion(
        round_id=motion_create.round_id,
        text=motion_create.text,
        infoslide=motion_create.infoslide,
    )
    session.add(motion)
    await session.flush()
    return motion.to_schema()


async def get_motion(
    session: AsyncSession,
    motion_id: int,
) -> Motion | None:
    motion = await session.get(models.Motion, motion_id)
    if motion is None:
        return None
    else:
        return motion.to_schema()


async def delete_motion(
    session: AsyncSession,
    motion_id: int,
) -> int | None:
    motion = await session.get(models.Motion, motion_id)
    if motion is None:
        return None

    await session.delete(motion)
    await session.flush()
    return motion_id


async def patch_motion(
    session: AsyncSession,
    motion_id: int,
    motion_patch: MotionPatch,
) -> Motion | None:
    motion = await session.get(models.Motion, motion_id)
    if motion is None:
        return None

    if motion_patch.text is not Unset:
        motion.text = motion_patch.text
    if motion_patch.infoslide is not Unset:
        motion.infoslide = motion_patch.infoslide

    await session.flush()
    return motion.to_schema()


async def list_motions(
    session: AsyncSession,
    list_motions_query: ListMotionsQuery,
) -> list[Motion]:
    """List a tournament's motions, in the order that their rounds are held."""
    query = (
        select(models.Motion)
        .join(models.Round)
        .where(models.Round.tournament_id == list_motions_query.tournament_id)
        .order_by(*round_order(), models.Motion.id)
    )
    if list_motions_query.round_id is not None:
        query = query.where(models.Motion.round_id == list_motions_query.round_id)

    motion_models = await session.scalars(query)
    return [motion_model.to_schema() for motion_model in motion_models]


async def count_motions(
    session: AsyncSession,
    round_id: int,
) -> int:
    counts = await session.scalars(
        select(func.count()).where(models.Motion.round_id == round_id),
    )
    return counts.one()
