import itertools

from hypothesis import given
from hypothesis import strategies as st

from tabbit.debating._pairing import cheapest_pairs_between
from tabbit.debating._pairing import cheapest_pairs_within


def test_as_many_pairs_as_possible_are_made_whatever_they_cost() -> None:
    """Two pairs that each cost the most are made, not one pair that costs nothing."""
    costs = {"a": {"x": (0,), "y": (9,)}, "b": {"x": (9,)}}

    pairs = cheapest_pairs_between(costs)

    assert pairs == {"a": "y", "b": "x"}


def test_first_amounts_are_kept_low_before_the_second_are_weighed() -> None:
    """The second amounts of two pairs add up to more than one could be, and lose."""
    costs = {"a": {"x": (0, 2), "y": (1, 0)}, "b": {"x": (0, 0), "y": (0, 2)}}

    pairs = cheapest_pairs_between(costs)

    assert pairs == {"a": "x", "b": "y"}


@given(
    costs=st.dictionaries(
        st.sampled_from("abc"),
        st.dictionaries(
            st.sampled_from("xyz"),
            st.tuples(st.integers(-3, 3), st.integers(-3, 3)),
            min_size=1,
        ),
        min_size=1,
    ),
)
def test_pairs_found_cost_the_least_of_the_ways_to_make_the_most(
    costs: dict[str, dict[str, tuple[int, int]]],
) -> None:
    """Totals are compared by their first amounts, and then by their second."""
    ways = {
        frozenset(zip(lefts, rights, strict=True))
        for count in range(1, len(costs) + 1)
        for lefts in itertools.combinations(sorted(costs), count)
        for rights in itertools.permutations("xyz", count)
        if all(right in costs[left] for left, right in zip(lefts, rights, strict=True))
    }
    most = max(len(way) for way in ways)
    totals = {
        way: (
            sum(costs[left][right][0] for left, right in way),
            sum(costs[left][right][1] for left, right in way),
        )
        for way in ways
        if len(way) == most
    }

    pairs = cheapest_pairs_between(costs)

    found = frozenset(pairs.items())
    assert found in totals
    assert totals[found] == min(totals.values())


def test_group_is_paired_off_at_the_least_cost_in_total() -> None:
    """Two pairs with small second amounts cost less than any larger first amount."""
    costs = {
        ("a", "b"): (0, 2),
        ("c", "d"): (0, 2),
        ("a", "c"): (1, 0),
        ("b", "d"): (0, 0),
    }

    pairs = cheapest_pairs_within(costs)

    assert {frozenset(pair) for pair in pairs} == {
        frozenset({"a", "b"}),
        frozenset({"c", "d"}),
    }
