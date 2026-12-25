"""Sending units from sources to sinks at the least cost, the transportation problem.

This is the successive shortest path algorithm for minimum-cost flow. Each source
and sink has a potential, kept so that no arc with capacity has a negative reduced
cost. Dijkstra's algorithm can then find the cheapest path. An arc is tight if its
reduced cost is zero.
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

    By complementary slackness, a plan has the least total cost if and only if it
    sends every unit to one of these sinks for its source. A source can have a
    sink here that no such plan sends it to.
    """
    sources, sinks = send_every_unit(supplies, demands, costs)
    tight = {}
    for source, node in sources.items():
        tight[source] = frozenset(
            sink
            for sink, cost in costs[source].items()
            if cost + node.potential == sinks[sink].potential
        )
    return tight


def cheapest_plan[Source, Sink](
    supplies: Mapping[Source, int],
    demands: Mapping[Sink, int],
    costs: Mapping[Source, Mapping[Sink, int]],
) -> dict[Source, dict[Sink, int]]:
    """Find a plan that has the least total cost, from what `tight_sinks` takes.

    Returns:
        The units that each source sends to each sink that it sends any to.
    """
    sources, sinks = send_every_unit(supplies, demands, costs)
    sink_at = {node: sink for sink, node in sinks.items()}
    return {
        source: {
            sink_at[arc.end]: arc.reverse.capacity
            for arc in node.arcs
            if arc.reverse.capacity > 0
        }
        for source, node in sources.items()
    }


def send_every_unit[Source, Sink](
    supplies: Mapping[Source, int],
    demands: Mapping[Sink, int],
    costs: Mapping[Source, Mapping[Sink, int]],
) -> tuple[dict[Source, Node], dict[Sink, Node]]:
    """Send every unit at the least total cost, and give the sources and the sinks."""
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

    return sources, sinks


def send(source: Node, limit: int) -> int:
    """Send units from a source along the cheapest path to a sink with unmet demand.

    The potentials are then lowered by how much nearer each source or sink is than
    the end of the path. No arc with capacity then has a negative reduced cost,
    including the reverses that the path adds capacity to.

    Returns:
        The number of units sent.
    """
    distances = {source: 0}
    arrived_by = {}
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
    """A source or a sink. A source has no unmet demand."""

    potential: int
    unmet_demand: int
    arcs: list[Arc] = field(default_factory=list)

    def add_arc(self, sink: Node, cost: int, capacity: int) -> None:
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

    Its `reverse` has capacity for the units that the arc has moved. Moving units
    along the reverse takes them back, which returns their cost.
    """

    start: Node
    end: Node
    cost: int
    capacity: int
    reverse: Arc = field(init=False)

    def reduced_cost(self) -> int:
        return self.cost + self.start.potential - self.end.potential

    def push(self, amount: int) -> None:
        self.capacity -= amount
        self.reverse.capacity += amount
