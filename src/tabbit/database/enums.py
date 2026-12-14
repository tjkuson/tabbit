import enum
from typing import final


@final
class TableName(enum.StrEnum):
    DEBATE = "debate"
    DEBATE_TEAM = "debate_team"
    JUDGE = "judge"
    JUDGE_TAG = "judge_tag"
    MOTION = "motion"
    ROUND = "round"
    SPEAKER = "speaker"
    SPEAKER_TAG = "speaker_tag"
    SPEECH = "speech"
    TAG = "tag"
    TEAM = "team"
    TOURNAMENT = "tournament"


@final
class RoundStatus(enum.StrEnum):
    """Status values for a round."""

    DRAFT = "draft"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
