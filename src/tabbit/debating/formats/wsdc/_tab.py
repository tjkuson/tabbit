import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never
from typing import final

from tabbit.debating.formats.wsdc._debates import PreliminaryDebate
from tabbit.debating.formats.wsdc._draw import draw
from tabbit.debating.formats.wsdc._regulations import Regulations
from tabbit.debating.formats.wsdc._standings import list_teams_with_too_many_substitutes
from tabbit.debating.formats.wsdc._standings import rank_teams
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawnRoundByRound
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import TabbitDrawnInAdvanceError
from tabbit.debating.rounds import list_debates
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.standings import SpeakerMeasure
from tabbit.debating.standings import SpeakerStanding
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_speakers
from tabbit.debating.standings import record_speakers
from tabbit.debating.teams import Entrant


@final
@dataclass(frozen=True, slots=True)
class TooManySubstitutes:
    """The team has given more substitute speeches than rule 7.1(c) lets it break with."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Tab:
    """The preliminary rounds of a WSDC tournament, and what the rules make of them."""

    entrants: Mapping[int, Entrant]
    rounds: Sequence[PreliminaryRound[PreliminaryDebate]]
    regulations: Regulations
    schedule: DrawSchedule

    def rank_teams(self, _contending: Collection[int], /) -> list[TeamStanding]:
        return rank_teams(
            self.entrants,
            list_debates(self.rounds),
            self.regulations.ballot_count,
        )

    def rule_out_teams(self) -> dict[int, TooManySubstitutes]:
        return {
            team_id: TooManySubstitutes()
            for team_id in list_teams_with_too_many_substitutes(
                list_debates(self.rounds),
            )
        }

    def rank_speakers(
        self,
        speaker_ids: Collection[int],
        kind: SpeechKind,
    ) -> list[SpeakerStanding]:
        records = record_speakers(speaker_ids, self.rounds, kind)
        return rank_speakers(records, SpeakerMeasure.AVERAGE)

    def draw_round(
        self,
        rounds_before: int,
        available: Collection[int],
        rng: random.Random,
    ) -> list[PreliminaryDebate]:
        match self.schedule:
            case DrawnInAdvance():
                raise TabbitDrawnInAdvanceError
            case DrawnRoundByRound():
                later_rounds = self.rounds[rounds_before + 1 :]
                return draw(
                    available,
                    {
                        team_id: entrant.seeding_group
                        for team_id, entrant in self.entrants.items()
                    },
                    self.schedule,
                    self.rounds[rounds_before].preparation,
                    self.rounds[:rounds_before],
                    [round_.preparation for round_ in later_rounds],
                    self.regulations.ballot_count,
                    rng,
                )
            case _:  # pragma: no cover
                assert_never(self.schedule)
