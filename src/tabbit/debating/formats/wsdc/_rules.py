from tabbit.debating.elimination import BracketKind
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.format_rules import DecidedBy
from tabbit.debating.format_rules import FormatRules
from tabbit.debating.format_rules import PreparedRounds
from tabbit.debating.formats.wsdc._sides import Side
from tabbit.debating.panel_sizes import PanelSizes


def rules() -> FormatRules[Side]:
    return FormatRules(
        name="WSDC",
        positions=Side,
        elimination_positions_by=DecidedBy.TOSS,
        speakers_per_team=3,
        has_replies=True,
        chair_settles_level_votes=False,
        panel_sizes=PanelSizes.ODD,
        bracket_kind=BracketKind.ONE_OF_TWO,
        usual_smallest_panel=3,
        preparation=PreparedRounds(first_preliminary=2, is_final_prepared=True),
        has_seeded_rounds=True,
        has_forfeits=True,
        usual_feedback=FeedbackExpectations.not_from_trainees(),
    )
