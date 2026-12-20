import enum
from typing import final


@final
class TableName(enum.StrEnum):
    ACCEPTED_INSTITUTION_CONFLICT = "accepted_institution_conflict"
    ACCEPTED_SAME_INSTITUTION = "accepted_same_institution"
    ACCEPTED_SPEAKER_CONFLICT = "accepted_speaker_conflict"
    CONFLICT_KIND = "conflict_kind"
    DEBATE = "debate"
    DEBATE_JUDGE = "debate_judge"
    DEBATE_ROOM = "debate_room"
    DEBATE_TEAM = "debate_team"
    INSTITUTION = "institution"
    INSTITUTION_CONFLICT = "institution_conflict"
    JUDGE = "judge"
    JUDGE_TAG = "judge_tag"
    MOTION = "motion"
    ROOM = "room"
    ROUND = "round"
    SPEAKER = "speaker"
    SPEAKER_CONFLICT = "speaker_conflict"
    SPEAKER_TAG = "speaker_tag"
    SPEECH = "speech"
    TAG = "tag"
    TEAM = "team"
    TOURNAMENT = "tournament"
    UNAVAILABLE_JUDGE = "unavailable_judge"
    UNAVAILABLE_ROOM = "unavailable_room"
    UNAVAILABLE_TEAM = "unavailable_team"
