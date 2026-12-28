from tabbit.debating.elimination import BracketKind
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.format_rules import DecidedBy
from tabbit.debating.format_rules import FormatRules
from tabbit.debating.format_rules import NoPreparedRounds
from tabbit.debating.formats.british_parliamentary._debates import Position
from tabbit.debating.panel_sizes import PanelSizes


def rules() -> FormatRules[Position]:
    return FormatRules(
        name="British Parliamentary",
        positions=Position,
        elimination_positions_by=DecidedBy.LOT,
        speakers_per_team=2,
        has_replies=False,
        chair_settles_level_votes=False,
        panel_sizes=PanelSizes.ANY,
        bracket_kind=BracketKind.TWO_OF_FOUR,
        usual_smallest_panel=1,
        preparation=NoPreparedRounds(),
        has_seeded_rounds=False,
        has_forfeits=False,
        usual_feedback=FeedbackExpectations.wudc(),
    )
