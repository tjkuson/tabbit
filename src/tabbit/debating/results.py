from collections.abc import Collection
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.exceptions import TabbitError

Undecided = sentinel("Undecided")


class TabbitResultError(TabbitError, ValueError):
    pass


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
