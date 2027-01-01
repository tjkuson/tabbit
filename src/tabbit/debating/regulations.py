"""Changing how a tournament does things once it is under way."""

from collections.abc import Collection
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import final

from tabbit.debating.speeches import SpeechKind
from tabbit.exceptions import TabbitError


@final
class TabbitOtherFormatError(TabbitError):
    pass


@final
class TabbitDrawMethodInUseError(TabbitError):
    pass


@final
class TabbitGivenMarksNotAllowedError(TabbitError):
    pass


@final
class TabbitBallotCountInUseError(TabbitError):
    pass


@final
class TabbitBreakRuleInUseError(TabbitError):
    pass


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Stage:
    """How far a tournament has got, which decides what it can still change.

    `marks_given` has each mark that a judge has given, if the format lets a tournament
    choose which ones they can give.
    """

    team_count: int
    has_preliminary_draw: bool
    marks_given: Mapping[SpeechKind, Collection[Fraction]]
    has_elimination_draw: bool
