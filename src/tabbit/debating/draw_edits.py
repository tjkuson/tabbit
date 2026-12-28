"""Editing the teams in a draw by hand, when it is too late to draw again."""

import collections
from collections.abc import Iterable
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import final

from tabbit.debating.debates import DebateId
from tabbit.debating.debates import TeamPositions
from tabbit.debating.feedback import TabbitDebateHasFeedbackError
from tabbit.debating.positions import TabbitPositionsNotInFormatError
from tabbit.debating.results import TabbitTeamWithdrewError
from tabbit.debating.rooms import TabbitDebateHeldError
from tabbit.debating.rounds import DebateStatus
from tabbit.debating.rounds import TabbitDebateChangedError
from tabbit.debating.rounds import TabbitOtherDrawError
from tabbit.debating.teams import TabbitTeamInMultipleDebatesError


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EditableDebate:
    """A debate in a preliminary round's draw, and what stops its teams from changing."""

    positions: TeamPositions
    revision: int
    status: DebateStatus
    has_feedback: bool


@final
@dataclass(frozen=True, slots=True)
class Edit:
    """The teams that a debate should have, in place of those at a revision of it."""

    positions: TeamPositions
    revision: int


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EditedDebate:
    """The teams that a debate has from now on, and which of them come and go."""

    positions: TeamPositions
    joining: AbstractSet[int]
    leaving: AbstractSet[int]


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class EditedDraw:
    """The debates that an edit changes, and what that means for the draw.

    A team that goes from one debate to another neither joins the draw nor leaves it.
    The debates that go ahead were forfeits until then.
    """

    debates: Mapping[DebateId, EditedDebate]
    joining: AbstractSet[int]
    leaving: AbstractSet[int]
    going_ahead: AbstractSet[DebateId]

    @property
    def keeps_teams(self) -> bool:
        """Whether every debate has the same teams as before, in some positions."""
        return all(len(debate.joining) == 0 for debate in self.debates.values())


def check_edits(
    drawn: Mapping[DebateId, EditableDebate],
    edits: Mapping[DebateId, Edit],
    *,
    withdrawn: AbstractSet[int],
) -> EditedDraw:
    """Work out what changes if debates have these teams, all at the same time.

    A debate that already has these teams in these positions does not change, whatever
    its revision. One that was held keeps its teams, but the positions that they were in
    can be put right.
    `withdrawn` is who had left the tournament by the round.

    Raises:
        TabbitOtherDrawError: If one of the debates is not in the draw.
        TabbitDebateChangedError: If one of the debates has a different revision.
        TabbitPositionsNotInFormatError: If the positions are another format's.
        TabbitDebateHeldError: If a debate that has a result would have other teams.
        TabbitDebateHasFeedbackError: If a debate that has feedback would.
        TabbitTeamWithdrewError: If a team that has withdrawn would join the draw, or
            make a debate a forfeit.
        TabbitTeamInMultipleDebatesError: If a team would be in two debates.
    """
    if not drawn.keys() >= edits.keys():
        raise TabbitOtherDrawError
    changes = {
        debate_id: edit
        for debate_id, edit in edits.items()
        if edit.positions != drawn[debate_id].positions
    }
    if any(
        edit.revision != drawn[debate_id].revision
        for debate_id, edit in changes.items()
    ):
        raise TabbitDebateChangedError

    debates = {
        debate_id: _edit_debate(drawn[debate_id], edit.positions, withdrawn)
        for debate_id, edit in changes.items()
    }
    positions = {debate_id: debate.positions for debate_id, debate in drawn.items()}
    positions |= {debate_id: debate.positions for debate_id, debate in debates.items()}
    _check_for_repeats(positions.values())
    joining = set[int]().union(*(debate.joining for debate in debates.values()))
    leaving = set[int]().union(*(debate.leaving for debate in debates.values()))
    if not withdrawn.isdisjoint(joining - leaving):
        raise TabbitTeamWithdrewError
    return EditedDraw(
        debates=debates,
        joining=joining - leaving,
        leaving=leaving - joining,
        going_ahead={
            debate_id
            for debate_id, debate in debates.items()
            if drawn[debate_id].status == DebateStatus.FORFEITED
            and withdrawn.isdisjoint(debate.positions.team_ids.values())
        },
    )


def _edit_debate(
    drawn: EditableDebate,
    positions: TeamPositions,
    withdrawn: AbstractSet[int],
) -> EditedDebate:
    if positions.kind is not drawn.positions.kind:
        raise TabbitPositionsNotInFormatError

    before = set(drawn.positions.team_ids.values())
    after = set(positions.team_ids.values())
    edited = EditedDebate(
        positions=positions,
        joining=after - before,
        leaving=before - after,
    )
    if len(edited.joining) == 0:
        return edited

    if drawn.status == DebateStatus.HELD:
        raise TabbitDebateHeldError
    if drawn.has_feedback:
        raise TabbitDebateHasFeedbackError
    if drawn.status != DebateStatus.FORFEITED and not withdrawn.isdisjoint(after):
        raise TabbitTeamWithdrewError
    return edited


def _check_for_repeats(debates: Iterable[TeamPositions]) -> None:
    places = collections.Counter(
        team_id for positions in debates for team_id in positions.team_ids.values()
    )
    repeated = {team_id for team_id, count in places.items() if count > 1}
    if len(repeated) > 0:
        raise TabbitTeamInMultipleDebatesError(repeated)
