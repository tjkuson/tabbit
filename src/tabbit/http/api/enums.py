import enum
from typing import final


@final
class Tags(enum.StrEnum):
    BALLOT = "ballot"
    DEBATE = "debate"
    JUDGE = "judge"
    MOTION = "motion"
    ROOM = "room"
    ROUND = "round"
    SPEAKER = "speaker"
    TAG = "tag"
    TEAM = "team"
    TOURNAMENT = "tournament"
