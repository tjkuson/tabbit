import itertools

from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating.power_pairing._transport import tight_sinks


@st.composite
def problems(
    draw: st.DrawFn,
) -> tuple[dict[str, int], dict[str, int], dict[str, dict[str, int]]]:
    """Draw supplies, demands, and costs for up to three sources and three sinks.

    The demands are those of some plan that sends every unit to a sink that its
    source can reach, so that there is a way to meet them.
    """
    costs = draw(
        st.dictionaries(
            st.sampled_from("abc"),
            st.dictionaries(st.sampled_from("xyz"), st.integers(-3, 5), min_size=1),
            min_size=1,
        ),
    )
    plan = {
        source: draw(st.lists(st.sampled_from(sorted(row)), max_size=2))
        for source, row in costs.items()
    }
    supplies = {source: len(sinks) for source, sinks in plan.items()}
    demands = {
        sink: sum(sinks.count(sink) for sinks in plan.values()) for sink in "xyz"
    }
    return supplies, demands, costs


@given(problem=problems())
def test_plan_is_cheapest_exactly_when_it_uses_the_sinks_found(
    problem: tuple[dict[str, int], dict[str, int], dict[str, dict[str, int]]],
) -> None:
    """Of the plans that meet every supply and demand, those found cost the least.

    A plan is found if it sends every unit to one of the sinks found for its
    source.
    """
    supplies, demands, costs = problem
    units = [source for source, supply in supplies.items() for _ in range(supply)]
    plans = [
        plan
        for plan in itertools.product(*(costs[source] for source in units))
        if all(plan.count(sink) == demand for sink, demand in demands.items())
    ]
    totals = {
        plan: sum(costs[source][sink] for source, sink in zip(units, plan, strict=True))
        for plan in plans
    }

    cheapest = {plan for plan, total in totals.items() if total == min(totals.values())}

    sinks = tight_sinks(supplies, demands, costs)

    found = {
        plan
        for plan in plans
        if all(sink in sinks[source] for source, sink in zip(units, plan, strict=True))
    }
    assert found == cheapest


def test_source_gives_up_a_sink_that_another_needs() -> None:
    """A source gives up its cheapest sink when another source can reach no other."""
    sinks = tight_sinks(
        supplies={"Manchester": 1, "Imperial": 1},
        demands={"first": 1, "second": 1},
        costs={
            "Manchester": {"first": 1, "second": 2},
            "Imperial": {"first": 1},
        },
    )

    assert "second" in sinks["Manchester"]
    assert sinks["Imperial"] == {"first"}


def test_sinks_cover_every_cheapest_plan() -> None:
    """A source's sinks cover every cheapest plan, not only the one the search ends on.

    A draw would otherwise leave out positions that a most even draw can give.
    """
    sinks = tight_sinks(
        supplies={"Manchester": 2, "Imperial": 1, "Oxford": 1},
        demands={"first": 1, "second": 1, "third": 2},
        costs={
            "Manchester": {"first": 0, "second": 0, "third": 3},
            "Imperial": {"third": 1},
            "Oxford": {"first": 1, "second": 0, "third": 3},
        },
    )

    assert sinks == {
        "Manchester": {"first", "second", "third"},
        "Imperial": {"third"},
        "Oxford": {"second", "third"},
    }
