from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import Team
from tabbit.debating.standings import SpeakerStanding
from tabbit.debating.standings import TeamStanding


@final
@dataclass(frozen=True, slots=True)
class RankedTeam:
    team: Team
    standing: TeamStanding


@final
@dataclass(frozen=True, slots=True)
class RankedSpeaker:
    speaker: Speaker
    team: Team
    standing: SpeakerStanding
