"""What the pages show differently for each format."""

from dataclasses import dataclass
from fractions import Fraction
from typing import assert_never
from typing import final

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating.elimination import BracketKind
from tabbit.debating.formats import Debate
from tabbit.debating.formats import Format
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import RoundKind
from tabbit.debating.rulings import RuledTeamResult
from tabbit.debating.rulings import Ruling
from tabbit.debating.standings import NoForfeits
from tabbit.debating.standings import TeamStanding


@final
@dataclass(frozen=True, slots=True)
class PageLink:
    route: str
    label: str


def list_result_pages(details: DebateDetails, format_: Format) -> list[PageLink]:
    if details.is_forfeit:
        return []

    page = name_result_page(format_, details.round.kind)
    is_ruled = isinstance(details.result, Ruling)
    match details.debate:
        case wsdc.EliminationDebateBeforeToss() if not details.is_decided:
            pages = [
                PageLink("toss_page", "Enter toss"),
                PageLink(page, "Enter walkover"),
            ]
        case australs.EliminationDebateBeforeToss():
            pages = [PageLink("toss_page", "Enter toss")]
        case (
            british_parliamentary.PreliminaryDebate()
            | british_parliamentary.EliminationDebate()
            | wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
            | australs.PreliminaryDebate()
            | australs.EliminationDebate()
        ):
            if is_ruled or not details.is_decided:
                pages = [PageLink(page, "Enter result")]
            else:
                pages = [PageLink(page, "Correct result")]
        case _:  # pragma: no cover
            assert_never(details.debate)

    label = "Correct ruling" if is_ruled else "Enter ruling"
    return [*pages, PageLink("ruling_page", label)]


def name_result_page(format_: Format, kind: RoundKind) -> str:
    match format_, kind:
        case Format.BRITISH_PARLIAMENTARY, RoundKind.PRELIMINARY:
            return "british_parliamentary_preliminary_result_page"
        case Format.BRITISH_PARLIAMENTARY, RoundKind.ELIMINATION:
            return "british_parliamentary_elimination_result_page"
        case Format.WSDC, _:
            return "wsdc_result_page"
        case Format.AUSTRALS, _:
            return "australs_result_page"
        case _:  # pragma: no cover
            assert_never((format_, kind))


def describe_results(debate: Debate) -> dict[int, str]:
    if isinstance(debate.outcome, Ruling) and len(debate.outcome.winning_team_ids) == 0:
        return dict.fromkeys(debate.positions.team_ids.values(), "does not count")

    match debate:
        case british_parliamentary.PreliminaryDebate():
            return {
                team_id: _describe_ranking(result)
                for team_id, result in debate.team_results().items()
            }
        case british_parliamentary.EliminationDebate():
            if debate.outcome is Undecided:
                return {}
            advancing = debate.advancing_team_ids()
            won, lost = (
                ("won", "lost") if len(advancing) == 1 else ("advanced", "eliminated")
            )
            how = " by ruling" if isinstance(debate.outcome, Ruling) else ""
            return {
                team_id: f"{won if team_id in advancing else lost}{how}"
                for team_id in debate.positions.team_ids.values()
            }
        case (
            wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            described = {
                team_id: _describe_votes(result)
                for team_id, result in debate.team_results().items()
            }
            match debate.outcome:
                case wsdc.Forfeit(withdrawn=withdrawn):
                    return described | dict.fromkeys(withdrawn, "withdrew")
                case _:
                    return described
        case (
            australs.PreliminaryDebate()
            | australs.EliminationDebateBeforeToss()
            | australs.EliminationDebate()
        ):
            return {
                team_id: _describe_decision(result)
                for team_id, result in debate.team_results().items()
            }
        case _:  # pragma: no cover
            assert_never(debate)


def list_unopposed_teams(details: DebateDetails) -> list[TeamDetails]:
    """List the teams with nobody to debate, as their opponent has withdrawn."""
    if not details.is_forfeit:
        return []
    return [
        team for team in details.teams.values() if team.id not in details.withdrawn_ids
    ]


def _describe_ranking(result: british_parliamentary.TeamResult) -> str:
    ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}[result.rank]
    return f"{ordinal}, {result.speaker_points} points"


def _describe_votes(result: wsdc.TeamResult) -> str:
    match result:
        case wsdc.JudgedTeamResult(votes_for=votes_for, votes_against=votes_against):
            is_panel_whole = (votes_for, votes_against) == (
                result.ballots_for,
                result.ballots_against,
            )
            votes = "" if is_panel_whole else f" ({votes_for}-{votes_against} cast)"
            score = describe_number(result.score)
            return f"{_count_ballots(result)}{votes}, {score} points"
        case wsdc.WalkoverTeamResult():
            return f"{_count_ballots(result)} by walkover"
        case wsdc.UnopposedTeamResult():
            return "opponent withdrew"
        case RuledTeamResult():
            return _describe_ruling(result)
        case _:  # pragma: no cover
            assert_never(result)


def _describe_ruling(result: RuledTeamResult) -> str:
    return "won by ruling" if result.has_won else "lost by ruling"


def _count_ballots(result: wsdc.JudgedTeamResult | wsdc.WalkoverTeamResult) -> str:
    verb = "won" if result.has_won else "lost"
    return f"{verb} {result.ballots_for}-{result.ballots_against}"


def _describe_decision(result: australs.TeamResult) -> str:
    match result:
        case australs.JudgedTeamResult(votes=votes):
            verb = "won" if result.has_won else "lost"
            counted = "1 vote" if votes == 1 else f"{votes} votes"
            return f"{verb} with {counted}, {describe_number(result.score)} points"
        case RuledTeamResult():
            return _describe_ruling(result)
        case _:  # pragma: no cover
            assert_never(result)


def describe_number(number: int | Fraction) -> str:
    return str(number) if number.is_integer() else f"{number:.2f}"


def describe_scores(standing: TeamStanding) -> dict[str, str]:
    """Say what a team is ranked by, in order of importance."""
    record = standing.record
    pending = record.pending_forfeits
    if pending is NoForfeits or pending == 0:
        waiting = ""
    else:
        waiting = f" (forfeits still to count: {pending})"
    names = [measure.value.replace("_", " ") for measure in record.measures]
    first, *others = map(describe_number, record.measures.values())
    return dict(
        zip(map(str.capitalize, names), [f"{first}{waiting}", *others], strict=True),
    )


def describe_break_sizes(size: int, kind: BracketKind) -> str:
    match kind:
        case BracketKind.TWO_OF_FOUR:
            return (
                f"A break cannot be of {size} teams. It has to be 4 or 6 times a power "
                "of 2, such as 8, 16, 24, or 48."
            )
        case BracketKind.ONE_OF_TWO:
            return "A break has to be of at least 2 teams."
        case _:  # pragma: no cover
            assert_never(kind)
