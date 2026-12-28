import enum
from typing import final


@final
class TableName(enum.StrEnum):
    ACCEPTED_JUDGE_INSTITUTION_CONFLICT = "accepted_judge_institution_conflict"
    ACCEPTED_JUDGE_JUDGE_CONFLICT = "accepted_judge_judge_conflict"
    ACCEPTED_JUDGE_SPEAKER_CONFLICT = "accepted_judge_speaker_conflict"
    ACCEPTED_SAME_INSTITUTION = "accepted_same_institution"
    ACCEPTED_SHARED_INSTITUTION = "accepted_shared_institution"
    ACCEPTED_SPEAKER_INSTITUTION_CONFLICT = "accepted_speaker_institution_conflict"
    ANNOUNCED_DEBATE = "announced_debate"
    ANNOUNCED_DRAW = "announced_draw"
    ANNOUNCED_JUDGE = "announced_judge"
    ANNOUNCED_TEAM = "announced_team"
    BALLOT = "ballot"
    BREAK_CATEGORY = "break_category"
    BREAK_CATEGORY_TAG = "break_category_tag"
    BREAK_CATEGORY_TAG_RULE = "break_category_tag_rule"
    BREAK_DEBATE = "break_debate"
    BREAK_ROUND = "break_round"
    BREAKING_JUDGE = "breaking_judge"
    BREAKING_TEAM = "breaking_team"
    BRITISH_PARLIAMENTARY_ADVANCING_TEAM = "british_parliamentary_advancing_team"
    BRITISH_PARLIAMENTARY_SPEECH = "british_parliamentary_speech"
    CONFLICT_KIND = "conflict_kind"
    DEBATE = "debate"
    DEBATE_JUDGE = "debate_judge"
    DEBATE_POSITION = "debate_position"
    DEBATE_RESULT = "debate_result"
    DEBATE_ROOM = "debate_room"
    DEBATE_TEAM = "debate_team"
    EXCLUDED_TEAM = "excluded_team"
    FEEDBACK = "feedback"
    INSTITUTION = "institution"
    JUDGE = "judge"
    JUDGE_SCORE_CHANGE = "judge_score_change"
    MOTION = "motion"
    PANEL_MEMBER = "panel_member"
    RECORDED_CONFLICT = "recorded_conflict"
    ROOM = "room"
    ROUND = "round"
    SPEAKER = "speaker"
    SPEAKER_TAG = "speaker_tag"
    TAG = "tag"
    TEAM = "team"
    TEAM_WITHDRAWAL = "team_withdrawal"
    TOSS = "toss"
    TOURNAMENT = "tournament"
    UNAVAILABLE_JUDGE = "unavailable_judge"
    UNAVAILABLE_ROOM = "unavailable_room"
    UNAVAILABLE_TEAM = "unavailable_team"
    WSDC_ABSENT_TEAM = "wsdc_absent_team"
    WSDC_ANNOUNCED_SPEAKER = "wsdc_announced_speaker"
    WSDC_MARKS = "wsdc_marks"
    WSDC_PANEL_DECISION = "wsdc_panel_decision"
    WSDC_TOURNAMENT = "wsdc_tournament"
    WSDC_SPEECH = "wsdc_speech"
    WSDC_START = "wsdc_start"


@final
class ConflictPartyTypes(enum.Enum):
    JUDGE_AND_INSTITUTION = "judge_and_institution"
    JUDGE_AND_JUDGE = "judge_and_judge"
    JUDGE_AND_SPEAKER = "judge_and_speaker"
    SPEAKER_AND_INSTITUTION = "speaker_and_institution"


@final
class FeedbackGiver(enum.Enum):
    JUDGE = "judge"
    TEAM = "team"
