import collections
import random
from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

from tabbit.debating.formats.australs._debates import PreliminaryDebate
from tabbit.debating.formats.australs._draw import draw
from tabbit.debating.formats.australs._regulations import Regulations
from tabbit.debating.formats.australs._results import IronPersonPermission
from tabbit.debating.formats.australs._results import NotIronPerson
from tabbit.debating.formats.australs._results import PanelDecision
from tabbit.debating.formats.australs._standings import rank_teams
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.rounds import list_debates
from tabbit.debating.rulings import Ruling
from tabbit.debating.speeches import SpeechKind
from tabbit.debating.standings import SpeakerMeasure
from tabbit.debating.standings import SpeakerStanding
from tabbit.debating.standings import TeamStanding
from tabbit.debating.standings import rank_speakers
from tabbit.debating.standings import record_speakers
from tabbit.debating.teams import Entrant


@final
@dataclass(frozen=True, slots=True)
class TooManyIronPersonRounds:
    """The team has debated too often without all of its speakers."""


@final
@dataclass(frozen=True, slots=True)
class IronPersonWithoutPermission:
    """The team debated without all of its speakers, and nobody had allowed it to."""


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Tab:
    """The preliminary rounds of an Australs tournament, and what the rules make of them."""

    entrants: Mapping[int, Entrant]
    rounds: Sequence[PreliminaryRound[PreliminaryDebate]]
    regulations: Regulations

    def rank_teams(self, contending: Collection[int], /) -> list[TeamStanding]:
        return rank_teams(
            self.entrants,
            list_debates(self.rounds),
            self.regulations.team_ranking,
            contending,
        )

    def rule_out_teams(
        self,
    ) -> dict[int, TooManyIronPersonRounds | IronPersonWithoutPermission]:
        """Give the teams that were iron-person too often, or without permission."""
        permissions = collections.defaultdict[int, list[IronPersonPermission]](list)
        for debate in list_debates(self.rounds):
            if not isinstance(debate.outcome, PanelDecision):
                continue
            for side, speakers in debate.outcome.ballot_set.speakers.values.items():
                if speakers.iron_person is not NotIronPerson:
                    team_id = debate.positions.team_ids[side]
                    permissions[team_id].append(speakers.iron_person)

        ruled_out = {}
        for team_id, of_team in permissions.items():
            if IronPersonPermission.NOT_GIVEN in of_team:
                ruled_out[team_id] = IronPersonWithoutPermission()
            elif len(of_team) > self.regulations.most_iron_person_rounds:
                ruled_out[team_id] = TooManyIronPersonRounds()
        return ruled_out

    def rank_speakers(
        self,
        speaker_ids: Collection[int],
        kind: SpeechKind,
    ) -> list[SpeakerStanding]:
        """Rank speakers by average, without a rank for those who missed many rounds."""
        records = record_speakers(speaker_ids, self.rounds, kind)
        return rank_speakers(
            records,
            SpeakerMeasure.AVERAGE,
            unranked=self._list_often_missing(records),
        )

    def _list_often_missing(self, speaker_ids: Collection[int]) -> list[int]:
        """List the speakers who missed too many of the rounds that are over.

        Whoever speaks in a debate gives at least one of the main speeches. If a debate
        has no ballots, nothing says who spoke, so nobody on its teams missed it.
        """
        records = record_speakers(speaker_ids, self.rounds, SpeechKind.SUBSTANTIVE)
        teams = self._list_teams_by_speaker()
        ruled = {
            (round_.id, team_id)
            for round_ in self.rounds
            for debate in round_.debates.values()
            if isinstance(debate.outcome, Ruling)
            for team_id in debate.positions.team_ids.values()
        }
        finished = {
            round_.id
            for round_ in self.rounds
            if len(round_.debates) > 0
            and all(
                debate.outcome is not Undecided for debate in round_.debates.values()
            )
        }
        often_missing = []
        for speaker_id, record in records.items():
            missed = [
                round_id
                for round_id in finished - {debate.round_id for debate in record.marks}
                if (round_id, teams[speaker_id]) not in ruled
            ]
            if len(missed) > self.regulations.most_missed_rounds:
                often_missing.append(speaker_id)
        return often_missing

    def _list_teams_by_speaker(self) -> dict[int, int]:
        """Give the team of each speaker who has given a main speech."""
        teams = dict[int, int]()
        for debate in list_debates(self.rounds):
            if isinstance(debate.outcome, PanelDecision):
                for side, speakers in debate.outcome.ballot_set.speakers.values.items():
                    team_id = debate.positions.team_ids[side]
                    teams |= dict.fromkeys(speakers.substantive, team_id)
        return teams

    def draw_round(
        self,
        rounds_before: int,
        available: Collection[int],
        rng: random.Random,
    ) -> list[PreliminaryDebate]:
        return draw(
            available,
            self.entrants,
            self.rounds[:rounds_before],
            self.regulations,
            rng,
        )
