from tabbit.debating.teams import SeedingGroup
from tabbit.debating.teams import count_uneven_groups


def test_quarters_can_differ_by_one_team() -> None:
    """Six teams do not divide by four."""
    groups = [
        SeedingGroup.A,
        SeedingGroup.A,
        SeedingGroup.B,
        SeedingGroup.C,
        SeedingGroup.C,
        SeedingGroup.D,
    ]

    assert count_uneven_groups(groups) == {}
