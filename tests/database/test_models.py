import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine


@pytest.mark.asyncio
@pytest.mark.parametrize("slug", ["", "zagreb open"])
async def test_database_refuses_an_invalid_slug(slug: str) -> None:
    """A slug that skips the API's checks is still refused."""
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            session.add(models.Tournament(name="Zagreb Open", slug=slug))

            with pytest.raises(IntegrityError, match="ck_tournament_slug"):
                await session.commit()
