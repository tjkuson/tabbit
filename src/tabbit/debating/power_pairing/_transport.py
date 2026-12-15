"""The transportation problem: sending units from sources to sinks at least cost.

This is the successive shortest path algorithm for minimum-cost flow. Units are
sent along one path at a time, always the cheapest path from a source to a sink
with unmet demand. A path can take back units that were sent earlier, which
returns what they cost.

Each source and sink has a potential. The reduced cost of an arc is its cost, plus
the potential at its start, less the potential at its end. The potentials are kept
so that no arc with capacity has a negative reduced cost. Dijkstra's algorithm can
then find the cheapest path.

An arc is tight if its reduced cost is zero. When every unit has been sent, a plan
has the least total cost exactly when every arc that it uses is tight. This is
complementary slackness.
"""

import heapq
import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field
from typing import final


def tight_sinks[Source, Sink](
    supplies: Mapping[Source, int],
    demands: Mapping[Sink, int],
    costs: Mapping[Source, Mapping[Sink, int]],
) -> dict[Source, frozenset[Sink]]:
    """Find the sinks that each source has a tight arc to once every unit is sent.

    A plan sends every unit of each source's supply to a sink, and gives each sink
    as many units as it demands. `costs` has, for each source, the cost of sending
    one unit to each sink that it can reach. The supplies must add up to the
    demands, and there must be a plan.

    Returns:
        The tight sinks of each source. A plan has the least total cost exactly
        when it sends every unit to one of these sinks for its source. A source
        can have a sink here that no such plan sends it to.
    """
    units = sum(supplies.values())
    sources = {source: Node(potential=0, unmet_demand=0) for source in supplies}
    sinks = {}
    for sink, demand in demands.items():
        lowest = min((row[sink] for row in costs.values() if sink in row), default=0)
        sinks[sink] = Node(potential=lowest, unmet_demand=demand)
    for source, row in costs.items():
        for sink, cost in row.items():
            sources[source].add_arc(sinks[sink], cost, capacity=units)

    for source, supply in supplies.items():
        unsent = supply
        while unsent > 0:
            unsent -= send(sources[source], limit=unsent)

    tight = {}
    for source, node in sources.items():
        tight[source] = frozenset(
            sink
            for sink, cost in costs[source].items()
            if cost + node.potential == sinks[sink].potential
        )
    return tight


def send(source: Node, limit: int) -> int:
    """Send units from a source along the cheapest path to a sink with unmet demand.

    The potentials are then lowered by how much nearer each source or sink is than
    the end of the path. No arc with capacity then has a negative reduced cost,
    including the reverses that the path adds capacity to.

    Returns:
        The number of units sent. That is as many as the limit, the sink's unmet
        demand, and the capacities on the path allow.
    """
    distances = {source: 0}
    arrived_by: dict[Node, Arc] = {}
    pushes = itertools.count()
    queue = [(0, next(pushes), source)]
    while True:
        distance, _, node = heapq.heappop(queue)
        if distance > distances[node]:
            continue

        if node.unmet_demand > 0:
            break

        for arc in node.arcs:
            further = distance + arc.reduced_cost()
            if arc.capacity > 0 and further < distances.get(arc.end, math.inf):
                distances[arc.end] = further
                arrived_by[arc.end] = arc
                heapq.heappush(queue, (further, next(pushes), arc.end))

    sink = node
    path = []
    while node is not source:
        arc = arrived_by[node]
        path.append(arc)
        node = arc.start

    for reached, reached_distance in distances.items():
        if reached_distance < distance:
            reached.potential -= distance - reached_distance

    amount = min(limit, sink.unmet_demand, *(arc.capacity for arc in path))
    for arc in path:
        arc.push(amount)
    sink.unmet_demand -= amount
    return amount


@final
@dataclass(eq=False, slots=True)
class Node:
    """A source or a sink.

    `unmet_demand` is the number of units that a sink is still short of. A source
    has none.
    """

    potential: int
    unmet_demand: int
    arcs: list[Arc] = field(default_factory=list)

    def add_arc(self, sink: Node, cost: int, capacity: int) -> None:
        """Add an arc from this source to a sink, and its reverse."""
        there = Arc(start=self, end=sink, cost=cost, capacity=capacity)
        back = Arc(start=sink, end=self, cost=-cost, capacity=0)
        there.reverse = back
        back.reverse = there
        self.arcs.append(there)
        sink.arcs.append(back)


@final
@dataclass(eq=False, slots=True)
class Arc:
    """A way to move units from its start to its end at a cost each.

    An arc from a source to a sink has capacity for every unit there is, because
    nothing limits how many units a source sends to one sink. Its `reverse`, from
    the sink to the source, has capacity for the units that have been sent. Moving
    units along the reverse takes them back, which returns their cost.
    """

    start: Node
    end: Node
    cost: int
    capacity: int
    reverse: Arc = field(init=False)

    def reduced_cost(self) -> int:
        """Return the cost, plus the start's potential, less the end's potential."""
        return self.cost + self.start.potential - self.end.potential

    def push(self, amount: int) -> None:
        """Move units along the arc, which adds capacity for them to its reverse."""
        self.capacity -= amount
        self.reverse.capacity += amount
