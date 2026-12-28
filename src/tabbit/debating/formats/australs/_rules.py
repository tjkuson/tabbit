from tabbit.debating.elimination import BracketKind
from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.format_rules import DecidedBy
from tabbit.debating.format_rules import FormatRules
from tabbit.debating.format_rules import NoPreparedRounds
from tabbit.debating.formats.australs._sides import Side
from tabbit.debating.panel_sizes import PanelSizes


def rules() -> FormatRules[Side]:
    return FormatRules(
        name="Australs",
        positions=Side,
        elimination_positions_by=DecidedBy.TOSS,
        speakers_per_team=3,
        has_replies=True,
        chair_settles_level_votes=True,
        panel_sizes=PanelSizes.ANY,
        bracket_kind=BracketKind.ONE_OF_TWO,
        usual_smallest_panel=1,
        preparation=NoPreparedRounds(),
        has_seeded_rounds=False,
        has_forfeits=False,
        usual_feedback=FeedbackExpectations.not_from_trainees(),
    )
