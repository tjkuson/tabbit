import enum
from collections.abc import Collection
from collections.abc import Iterable
from typing import assert_never
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.exceptions import TabbitError

Undecided = sentinel("Undecided")


class TabbitResultError(TabbitError, ValueError):
    pass


@final
class TabbitResultKindError(TabbitResultError):
    def __init__(self) -> None:
        super().__init__("The result is not of the kind that the debate takes.")


@final
class TabbitSidesNotSetError(TabbitError):
    def __init__(self) -> None:
        super().__init__("The teams have still to toss for their sides.")


@final
class TabbitTeamWithdrewError(TabbitError):
    def __init__(self) -> None:
        super().__init__("A team in the debate has withdrawn from the tournament.")


@final
class TabbitAdvancingCountError(TabbitResultError):
    def __init__(self, advancing_count: int) -> None:
        super().__init__(f"The debate has {advancing_count} advancing teams.")
        self.advancing_count = advancing_count


@final
class TabbitSpeakerNotOnTeamError(TabbitError):
    pass


@final
class TabbitJudgesWithoutVoteError(TabbitError):
    def __init__(self, judge_ids: Collection[JudgeId]) -> None:
        super().__init__(f"Judges {sorted(judge_ids)} have no vote in the debate.")
        self.judge_ids = judge_ids


@final
class TabbitJudgesWithoutBallotError(TabbitError):
    def __init__(self, judge_ids: Collection[JudgeId]) -> None:
        super().__init__(f"Judges {sorted(judge_ids)} gave no ballot.")
        self.judge_ids = judge_ids


@final
class Ballots(enum.Enum):
    """Who gives a ballot in a debate. Nobody does if a team was absent from it."""

    NOBODY = "nobody"
    WHOLE_PANEL = "whole_panel"
    EACH_JUDGE = "each_judge"


@final
class ResultKind(enum.Enum):
    BRITISH_PARLIAMENTARY_PRELIMINARY = "british_parliamentary_preliminary"
    BRITISH_PARLIAMENTARY_ELIMINATION = "british_parliamentary_elimination"
    WSDC_PANEL_DECISION = "wsdc_panel_decision"
    WSDC_WALKOVER = "wsdc_walkover"

    @property
    def ballots(self) -> Ballots:
        match self:
            case (
                ResultKind.BRITISH_PARLIAMENTARY_PRELIMINARY
                | ResultKind.BRITISH_PARLIAMENTARY_ELIMINATION
            ):
                return Ballots.WHOLE_PANEL
            case ResultKind.WSDC_PANEL_DECISION:
                return Ballots.EACH_JUDGE
            case ResultKind.WSDC_WALKOVER:
                return Ballots.NOBODY
            case _:  # pragma: no cover
                assert_never(self)


def check_speakers(speaker_ids: Iterable[int], on_team: Collection[int]) -> None:
    """Check that the speakers for a team are on it.

    Raises:
        TabbitSpeakerNotOnTeamError: If one of them is not.
    """
    if not set(on_team).issuperset(speaker_ids):
        raise TabbitSpeakerNotOnTeamError
