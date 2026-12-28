"""Pairing things off at the least cost.

A cost is a list of amounts, of the same length for every pair. Total costs compare
by their first amounts, then by their second, and so on.
"""

from collections.abc import Mapping
from collections.abc import Sequence

import networkx as nx

from tabbit.debating._transport import cheapest_plan

_Nowhere = sentinel("_Nowhere")


def cheapest_pairs_within[Item](
    costs: Mapping[tuple[Item, Item], Sequence[int]],
) -> list[tuple[Item, Item]]:
    """Pair everything in a group off with something else in it, at least cost.

    Two things can only be a pair if there is a cost for them, in one order or the
    other. There must be a way to pair everything off. The pairs are in no particular
    order.
    """
    item_count = len({item for pair in costs for item in pair})
    graph = nx.Graph()
    for (one, other), number in _as_single_numbers(costs, item_count // 2).items():
        graph.add_edge(one, other, weight=number)
    return list(nx.min_weight_matching(graph))


def cheapest_pairs_between[Left, Right](
    costs: Mapping[Left, Mapping[Right, Sequence[int]]],
) -> dict[Left, Right]:
    """Pair as many on the left as possible with one each on the right, at least cost.

    This is a transportation problem. A unit can go nowhere and a need can be met
    from nowhere, so there is always a plan. Meeting a need from nowhere costs more
    than any real pairs could, so a cheapest plan makes as many pairs as possible.
    """
    rights = list(dict.fromkeys(right for row in costs.values() for right in row))
    most_pairs = min(len(costs), len(rights))
    numbers = _as_single_numbers(
        {
            (left, right): cost
            for left, row in costs.items()
            for right, cost in row.items()
        },
        most_pairs,
    )
    more_than_any_pairs = most_pairs * max(numbers.values(), default=0) + 1
    supplies = dict.fromkeys(costs, 1) | {_Nowhere: len(rights)}
    demands = dict.fromkeys(rights, 1) | {_Nowhere: len(costs)}
    from_left = {
        left: {right: numbers[left, right] for right in row} | {_Nowhere: 0}
        for left, row in costs.items()
    }
    from_nowhere = dict.fromkeys(rights, more_than_any_pairs) | {_Nowhere: 0}
    plan = cheapest_plan(supplies, demands, from_left | {_Nowhere: from_nowhere})
    return {
        left: right for left in costs for right in plan[left] if right is not _Nowhere
    }


def turn_evenly[Item](pairs: Sequence[tuple[Item, Item]]) -> list[tuple[Item, Item]]:
    """Turn pairs around so that everything is first as often as second, or one off.

    A walk that goes through every pair once, from its first to its second, and ends
    where it started has to leave each thing as often as it arrives. There is one if
    nothing is in an odd number of pairs, so anything that is gets one with nowhere.
    """
    graph = nx.MultiGraph()
    for place, (one, other) in enumerate(pairs):
        graph.add_edge(one, other, place)
    odd = [item for item, pair_count in graph.degree() if pair_count % 2 == 1]
    for item in odd:
        graph.add_edge(item, _Nowhere, _Nowhere)

    turned = {}
    for connected in nx.connected_components(graph):
        for one, other, place in nx.eulerian_circuit(
            graph.subgraph(connected),
            keys=True,
        ):
            turned[place] = (one, other)
    return [turned[place] for place in range(len(pairs))]


def _as_single_numbers[Key](
    costs: Mapping[Key, Sequence[int]],
    most_added: int,
) -> dict[Key, int]:
    """Give each cost one number, whose totals compare as the totals of its amounts.

    At most `most_added` of the costs are added up. Each amount is scaled past the most
    that the later amounts of them could come to together.
    """
    lowest: list[int] = [min(place) for place in zip(*costs.values(), strict=True)]
    highest: list[int] = [max(place) for place in zip(*costs.values(), strict=True)]
    scales = [
        most_added * (high - low) + 1 for low, high in zip(lowest, highest, strict=True)
    ]

    def as_single_number(amounts: Sequence[int]) -> int:
        number = 0
        for amount, low, scale in zip(amounts, lowest, scales, strict=True):
            number = number * scale + amount - low
        return number

    return {key: as_single_number(amounts) for key, amounts in costs.items()}
