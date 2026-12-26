from dataclasses import dataclass
from typing import final

from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.team import Team
from tabbit.debating.british_parliamentary import SpeakerStanding
from tabbit.debating.british_parliamentary import TeamStanding


@final
@dataclass(frozen=True, slots=True)
class RankedTeam:
    team: Team
    standing: TeamStanding


@final
@dataclass(frozen=True, slots=True)
class DebateInRound:
    round_id: int
    debate_id: int


@final
@dataclass(frozen=True, slots=True)
class RankedSpeaker:
    """A speaker and their standing, with its debates in the order of the rounds."""

    speaker: Speaker
    team: Team
    standing: SpeakerStanding[DebateInRound]
