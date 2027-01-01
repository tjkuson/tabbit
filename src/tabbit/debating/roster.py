"""The people whom the result of a debate can be about."""

from collections.abc import Collection
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import final

from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.results import TabbitJudgesWithoutBallotError
from tabbit.debating.results import TabbitJudgesWithoutVoteError
from tabbit.debating.results import TabbitSpeakerNotOnTeamError

NoChair = sentinel("NoChair")


@final
@dataclass(frozen=True, slots=True, kw_only=True)
class Roster:
    """The speakers of each team, by its ID, and the judges."""

    speaker_ids: Mapping[int, Collection[int]]
    judge_roles: Mapping[JudgeId, JudgeRole]

    def check_speakers(self, team_id: int, speaker_ids: Collection[int]) -> None:
        """Check that the speakers for a team are on it.

        Raises:
            TabbitSpeakerNotOnTeamError: If one of them is not.
        """
        if not set(self.speaker_ids[team_id]).issuperset(speaker_ids):
            raise TabbitSpeakerNotOnTeamError

    def check_ballots(
        self,
        gave: AbstractSet[JudgeId],
        *,
        absent: AbstractSet[JudgeId] = frozenset(),
        absent_before: AbstractSet[JudgeId] = frozenset(),
    ) -> None:
        """Check who gave a ballot, and who should have but was absent.

        Those in `absent_before` were absent by the debate's last result, and can have
        left the debate since.

        Raises:
            TabbitJudgesWithoutVoteError: If one of them has no vote in the debate.
            TabbitJudgesWithoutBallotError: If a judge who has a vote did neither.
        """
        with_vote = {
            judge_id for judge_id, role in self.judge_roles.items() if role.has_vote
        }
        without_vote = (gave | (absent - absent_before)) - with_vote
        if len(without_vote) > 0:
            raise TabbitJudgesWithoutVoteError(without_vote)
        without_ballot = with_vote - gave - absent
        if len(without_ballot) > 0:
            raise TabbitJudgesWithoutBallotError(without_ballot)

    def find_chair(self) -> JudgeId | NoChair:
        for judge_id, role in self.judge_roles.items():
            if role == JudgeRole.CHAIR:
                return judge_id
        return NoChair
