import enum
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from typing import final

from tabbit.exceptions import TabbitError


@final
class TeamKind(enum.Enum):
    """A swing team makes up the numbers, and cannot break or be ranked for awards."""

    COMPETING = "competing"
    SWING = "swing"


@final
class SeedingGroup(enum.Enum):
    """The quarter of the teams that a team was seeded in, from the strongest.

    A team that is unseeded can meet any other in the seeded rounds.
    """

    A = "a"
    B = "b"
    C = "c"
    D = "d"
    UNSEEDED = "unseeded"


@final
class TabbitTeamsUnseededError(TabbitError):
    def __init__(self, team_ids: Collection[int]) -> None:
        super().__init__(f"Teams {sorted(team_ids)} are unseeded, unlike the others.")
        self.team_ids = team_ids


@final
class TabbitTeamInMultipleDebatesError(TabbitError):
    def __init__(self, team_ids: set[int]) -> None:
        super().__init__(f"Teams {team_ids} would be in multiple debates.")
        self.team_ids = team_ids


def check_seeding(groups: Mapping[int, SeedingGroup]) -> None:
    """Check that every team has a seeding group, or that none has.

    Raises:
        TabbitTeamsUnseededError: If only some of them have.
    """
    unseeded = [
        team_id for team_id, group in groups.items() if group == SeedingGroup.UNSEEDED
    ]
    if 0 < len(unseeded) < len(groups):
        raise TabbitTeamsUnseededError(unseeded)


def count_uneven_groups(groups: Sequence[SeedingGroup]) -> dict[SeedingGroup, int]:
    """Count the teams in each group, or nothing if the groups are quarters.

    Quarters can differ by one team, as the number of teams may not divide by four.
    """
    sizes = {
        group: groups.count(group)
        for group in SeedingGroup
        if group != SeedingGroup.UNSEEDED
    }
    if max(sizes.values()) - min(sizes.values()) > 1:
        return sizes
    else:
        return {}
