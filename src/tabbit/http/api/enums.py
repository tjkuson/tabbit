import enum
from typing import final


@final
class Tags(enum.StrEnum):
    DEBATE = "debate"
    JUDGE = "judge"
    MOTION = "motion"
    ROUND = "round"
    SPEAKER = "speaker"
    TAG = "tag"
    TEAM = "team"
    TOURNAMENT = "tournament"
