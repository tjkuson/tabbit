import itertools
from collections.abc import Mapping
from operator import itemgetter
from typing import Protocol
from typing import Self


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
