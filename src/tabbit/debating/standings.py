"""Ranking the teams and speakers of a tournament on its preliminary rounds."""

import enum
import itertools
from collections.abc import Collection
from collections.abc import Iterable
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from operator import itemgetter
from statistics import mean
from typing import Protocol
from typing import Self
from typing import assert_never
from typing import final

from tabbit.debating.rounds import DebateInRound
from tabbit.debating.rounds import PreliminaryRound
from tabbit.debating.speeches import SpeechKind


class Score(Protocol):
    def __lt__(self, other: Self, /) -> bool: ...


def rank_from_best[S: Score](scores: Mapping[int, S]) -> list[tuple[int, int]]:
    """Give each rank and the ID that has it. IDs with equal scores share a rank."""
    score_of = itemgetter(1)
    best_first = sorted(scores.items(), key=score_of, reverse=True)
    ranked: list[tuple[int, int]] = []
    for _, level in itertools.groupby(best_first, key=score_of):
        rank = len(ranked) + 1
        ranked += [(rank, id_) for id_ in sorted(id_ for id_, _ in level)]
    return ranked


@final
class TeamMeasure(enum.Enum):
    """What the formats rank teams by. Each uses some of them, in an order of its own.

    `DRAW_STRENGTH` and `OPPONENTS_WINS` add up the points or wins of every team that a
    team has met. `HEAD_TO_HEAD` counts wins against the team that it is level with.
    """

    TEAM_POINTS = "team_points"
    WINS = "wins"
    WIN_RATIO = "win_ratio"
    BALLOTS = "ballots"
    SPEAKER_POINTS = "speaker_points"
    AVERAGE_SCORE = "average_score"
    FIRSTS = "firsts"
    SECONDS = "seconds"
    DRAW_STRENGTH = "draw_strength"
    HEAD_TO_HEAD = "head_to_head"
    OPPONENTS_SPEAKER_POINTS = "opponents_speaker_points"
    OPPONENTS_WINS = "opponents_wins"


NoForfeits = sentinel("NoForfeits")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class TeamRecord:
    """How a team has done in the debates that count so far.

    The points are its team points, or its wins if the format has none. The measures
    are what puts it above or below others, in order of importance. If the format has
    forfeits, `pending_forfeits` counts the debates that the team is unopposed in and
    that nothing else here has yet.
    """

    debate_count: int
    points: int
    measures: frozendict[TeamMeasure, int | Fraction]
    pending_forfeits: int | NoForfeits = NoForfeits

    @property
    def bracket(self) -> int | Fraction:
        """The most important measure, by which a draw puts teams together."""
        most_important, *_ = self.measures.values()
        return most_important


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class TeamStanding:
    rank: int
    team_id: int
    record: TeamRecord


def rank_by_measures(records: Mapping[int, TeamRecord]) -> list[TeamStanding]:
    """Rank teams from the best. Those that are level share a rank."""
    ranked = rank_from_best(
        {team_id: [*record.measures.values()] for team_id, record in records.items()},
    )
    return [
        TeamStanding(rank=rank, team_id=team_id, record=records[team_id])
        for rank, team_id in ranked
    ]


@final
@dataclass(frozen=True, slots=True)
class SpeakerRecord:
    """What a speaker got in each debate where they gave a speech that counts."""

    marks: frozendict[DebateInRound, Fraction]

    @property
    def total(self) -> Fraction:
        return sum(self.marks.values(), Fraction())

    @property
    def average(self) -> Fraction:
        return mean(self.marks.values())


@final
class SpeakerMeasure(enum.Enum):
    """What puts one speaker above another."""

    TOTAL = "total"
    AVERAGE = "average"

    def of(self, record: SpeakerRecord) -> Fraction:
        match self:
            case SpeakerMeasure.TOTAL:
                return record.total
            case SpeakerMeasure.AVERAGE:
                return record.average
            case _:  # pragma: no cover
                assert_never(self)


Unranked = sentinel("Unranked")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class SpeakerStanding:
    """A speaker's place among the others, unless they spoke too rarely to have one.

    `ranked_by` is what the format compares speakers by.
    """

    rank: int | Unranked
    speaker_id: int
    ranked_by: SpeakerMeasure
    record: SpeakerRecord


class MarkedDebate(Protocol):
    def speaker_marks(self, kind: SpeechKind) -> Mapping[int, Fraction]:
        """Give what each speaker got for a kind of speech, if it counts."""


def record_speakers[Debate: MarkedDebate](
    speaker_ids: Collection[int],
    rounds: Iterable[PreliminaryRound[Debate]],
    kind: SpeechKind,
) -> dict[int, SpeakerRecord]:
    """Gather what these speakers got for a kind of speech, in order of round.

    A speaker who has not given a speech that counts has no record.
    """
    by_speaker: dict[int, dict[DebateInRound, Fraction]] = {}
    for round_ in rounds:
        for debate_id, debate in round_.debates.items():
            for speaker_id, mark in debate.speaker_marks(kind).items():
                if speaker_id in speaker_ids:
                    marks = by_speaker.setdefault(speaker_id, {})
                    marks[DebateInRound(round_.id, debate_id)] = mark
    return {
        speaker_id: SpeakerRecord(frozendict(by_debate))
        for speaker_id, by_debate in by_speaker.items()
    }


def rank_speakers(
    records: Mapping[int, SpeakerRecord],
    measure: SpeakerMeasure,
    *,
    unranked: Collection[int] = (),
) -> list[SpeakerStanding]:
    """Rank speakers from the best, and then list those who are not ranked.

    Speakers that are level share a rank.
    """
    measured = {
        speaker_id: measure.of(record) for speaker_id, record in records.items()
    }
    ranked = rank_from_best(
        {
            speaker_id: score
            for speaker_id, score in measured.items()
            if speaker_id not in unranked
        },
    )
    without_rank = rank_from_best(
        {speaker_id: measured[speaker_id] for speaker_id in unranked},
    )
    return [
        SpeakerStanding(
            rank=rank,
            speaker_id=speaker_id,
            ranked_by=measure,
            record=records[speaker_id],
        )
        for rank, speaker_id in [
            *ranked,
            *((Unranked, speaker_id) for _, speaker_id in without_rank),
        ]
    ]
