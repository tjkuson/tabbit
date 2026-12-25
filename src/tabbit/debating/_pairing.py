"""Pairing things off at the least cost, as a transportation problem.

A unit can go nowhere and a need can be met from nowhere, so there is always a
plan. Meeting a need from nowhere costs more than any real pairs could, so a
cheapest plan makes as many pairs as possible.
"""

from collections.abc import Mapping
from collections.abc import Sequence

from tabbit.debating._transport import cheapest_plan

_Nowhere = sentinel("_Nowhere")


def cheapest_pairs[Left, Right](
    costs: Mapping[Left, Mapping[Right, Sequence[int]]],
) -> dict[Left, Right]:
    """Pair as many on the left as possible with one each on the right, at least cost.

    A cost is a list of amounts, of the same length for every pair. Total costs
    compare by their first amounts, then by their second, and so on.
    """
    rights = list(dict.fromkeys(right for row in costs.values() for right in row))
    most_pairs = min(len(costs), len(rights))
    numbers = _as_single_numbers(costs, most_pairs)
    every_number = [number for row in numbers.values() for number in row.values()]
    more_than_any_pairs = most_pairs * max(every_number, default=0) + 1
    supplies = dict.fromkeys(costs, 1) | {_Nowhere: len(rights)}
    demands = dict.fromkeys(rights, 1) | {_Nowhere: len(costs)}
    from_left = {left: row | {_Nowhere: 0} for left, row in numbers.items()}
    from_nowhere = dict.fromkeys(rights, more_than_any_pairs) | {_Nowhere: 0}
    plan = cheapest_plan(supplies, demands, from_left | {_Nowhere: from_nowhere})
    return {
        left: right for left in costs for right in plan[left] if right is not _Nowhere
    }


def _as_single_numbers[Left, Right](
    costs: Mapping[Left, Mapping[Right, Sequence[int]]],
    most_pairs: int,
) -> dict[Left, dict[Right, int]]:
    """Give each pair one number, whose totals compare as the totals of its amounts.

    Each amount is scaled past the most that the later amounts of every pair could
    come to together.
    """
    every_cost = [amounts for row in costs.values() for amounts in row.values()]
    lowest: list[int] = [min(place) for place in zip(*every_cost, strict=True)]
    highest: list[int] = [max(place) for place in zip(*every_cost, strict=True)]
    scales = [
        most_pairs * (high - low) + 1 for low, high in zip(lowest, highest, strict=True)
    ]

    def as_single_number(amounts: Sequence[int]) -> int:
        number = 0
        for amount, low, scale in zip(amounts, lowest, scales, strict=True):
            number = number * scale + amount - low
        return number

    return {
        left: {right: as_single_number(amounts) for right, amounts in row.items()}
        for left, row in costs.items()
    }
