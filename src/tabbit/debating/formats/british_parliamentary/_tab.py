import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Never
from typing import final

from tabbit.debating.formats.british_parliamentary._debates import PreliminaryDebate
from tabbit.debating.formats.british_parliamentary._draw import draw
from tabbit.debating.formats.british_parliamentary._draw import team_histories
from tabbit.debating.formats.british_parliamentary._standings import rank_teams
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import list_debates
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.standings import SpeakerMeasure
from tabbit.debating.standings import SpeakerStanding
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_speakers
from tabbit.debating.standings import record_speakers
from tabbit.debating.teams import Entrant


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Tab:
    """The preliminary rounds of a tournament, and what the rules make of them."""

    entrants: Mapping[int, Entrant]
    rounds: Sequence[PreliminaryRound[PreliminaryDebate]]

    def rank_teams(self, _contending: Collection[int], /) -> list[TeamStanding]:
        return rank_teams(self.entrants, list_debates(self.rounds))

    def rule_out_teams(self) -> dict[int, Never]:
        return {}

    def rank_speakers(
        self,
        speaker_ids: Collection[int],
        kind: SpeechKind,
    ) -> list[SpeakerStanding]:
        records = record_speakers(speaker_ids, self.rounds, kind)
        return rank_speakers(records, SpeakerMeasure.TOTAL)

    def draw_round(
        self,
        rounds_before: int,
        available: Collection[int],
        rng: random.Random,
    ) -> list[PreliminaryDebate]:
        histories = team_histories(
            self.entrants,
            [[*round_.debates.values()] for round_ in self.rounds[:rounds_before]],
        )
        return draw(
            {team_id: histories[team_id] for team_id in available}, rng.randrange
        )
