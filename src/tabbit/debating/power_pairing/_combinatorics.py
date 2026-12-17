"""Counting arrangements, and choosing one of them by number.

Once the arrangements of something have been counted, a `Ticket` turns each number
below the count into a different one of them. A number picked at random then
gives every arrangement the same chance. This is known as unranking.
"""

import bisect
import itertools
import math
from collections.abc import Iterable
from collections.abc import Iterator
from collections.abc import Sequence
from typing import Self
from typing import final


def multinomial(sizes: Iterable[int]) -> int:
    """Count the ways to deal distinct items into hands of these sizes."""
    ways = 1
    dealt = 0
    for size in sizes:
        dealt += size
        ways *= math.comb(dealt, size)
    return ways


def compositions(total: int, limits: Sequence[int]) -> Iterator[tuple[int, ...]]:
    """Yield every way to split a total into parts that are each within a limit."""
    if len(limits) == 0:
        if total == 0:
            yield ()
        return

    first, *rest = limits
    for part in range(min(first, total) + 1):
        for others in compositions(total - part, rest):
            yield (part, *others)


@final
class Ticket:
    """A number below a count, which is used up by making choices.

    Each choice uses part of the number and leaves the rest for the choices after
    it. Every number makes a different run of choices as long as the runs that
    could be made are as many as the count.
    """

    def __init__(self, number: int, count: int) -> None:
        """Make a ticket.

        Raises:
            IndexError: If the number is negative, or is not below the count.
        """
        if number not in range(count):
            raise IndexError(number)

        self._number = number

    def split(self, count: int) -> Self:
        """Take off a ticket for choices that can be made in this many ways."""
        self._number, number = divmod(self._number, count)
        return type(self)(number, count)

    def one_of[Option](self, options: Iterable[tuple[Option, int]]) -> Option:
        """Choose an option.

        Each option comes with the number of ways that the choices after it can be
        made.

        Raises:
            IndexError: If the options have too few ways between them for the
                number.
        """
        choices = list(options)
        ends = list(itertools.accumulate(ways for _, ways in choices))
        place = bisect.bisect(ends, self._number)
        option, ways = choices[place]
        self._number -= ends[place] - ways
        return option

    def some_of[Item](
        self,
        items: Sequence[Item],
        size: int,
    ) -> tuple[list[Item], list[Item]]:
        """Choose this many of the items.

        Returns:
            The items chosen, and the rest.
        """
        count = math.comb(len(items), size)
        self._number, number = divmod(self._number, count)
        chosen = []
        rest = []
        for place, item in enumerate(items):
            after = len(items) - place - 1
            wanted = size - len(chosen)
            without_item = math.comb(after, wanted)
            if number < without_item:
                rest.append(item)
            else:
                chosen.append(item)
                number -= without_item
        return chosen, rest

    def deal[Item](
        self,
        items: Sequence[Item],
        sizes: Iterable[int],
    ) -> list[list[Item]]:
        """Deal all of the items into hands of these sizes."""
        hands: list[list[Item]] = []
        undealt = list(items)
        for size in sizes:
            hand, undealt = self.some_of(undealt, size)
            hands.append(hand)
        return hands

    def order[Item](self, items: Sequence[Item]) -> list[Item]:
        """Put the items in an order."""
        remaining = list(items)
        ordered = []
        while len(remaining) > 0:
            self._number, place = divmod(self._number, len(remaining))
            ordered.append(remaining.pop(place))
        return ordered
