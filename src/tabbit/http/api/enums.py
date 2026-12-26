import enum
from typing import final


@final
class Tags(enum.Enum):
    BALLOT = "ballot"
    BREAK = "break"
    CONFLICT_KIND = "conflict kind"
    DEBATE = "debate"
    FEEDBACK = "feedback"
    INSTITUTION = "institution"
    JUDGE = "judge"
    MOTION = "motion"
    PANEL = "panel"
    ROOM = "room"
    ROUND = "round"
    SPEAKER = "speaker"
    TAG = "tag"
    TEAM = "team"
    TOURNAMENT = "tournament"
