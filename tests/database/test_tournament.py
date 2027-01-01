import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database.operations.tournament import create_tournament
from tabbit.database.operations.tournament import patch_tournament
from tabbit.database.schemas.tournament import TournamentCreate
from tabbit.database.schemas.tournament import TournamentPatch
from tabbit.database.session import create_schema
from tabbit.database.session import open_engine
from tabbit.debating.formats import Format
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.regulations import TabbitOtherFormatError


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("format_", "other"),
    [
        pytest.param(Format.BRITISH_PARLIAMENTARY, Format.WSDC, id="bp"),
        pytest.param(Format.WSDC, Format.AUSTRALS, id="wsdc"),
        pytest.param(Format.AUSTRALS, Format.WSDC, id="australs"),
    ],
)
async def test_tournament_has_the_regulations_of_its_own_format(
    format_: Format,
    other: Format,
) -> None:
    async with open_engine("sqlite+aiosqlite:///:memory:") as engine:
        await create_schema(engine)
        async with AsyncSession(engine) as session:
            await create_tournament(
                session,
                TournamentCreate(
                    name="Manchester Open",
                    abbreviation=None,
                    slug="open",
                    same_institution_rule=SameInstitutionRule.NEVER,
                    panel_institution_rule=PanelInstitutionRule.AVOID,
                    feedback_expectations=format_.rules.usual_feedback,
                    regulations=format_.usual_regulations,
                ),
            )
            with pytest.raises(TabbitOtherFormatError):
                await patch_tournament(
                    session,
                    1,
                    TournamentPatch(regulations=other.usual_regulations),
                )
