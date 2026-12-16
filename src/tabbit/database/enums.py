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
