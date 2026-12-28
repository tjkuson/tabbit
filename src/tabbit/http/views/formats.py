"""What the pages show differently for each format."""

from dataclasses import dataclass
from fractions import Fraction
from typing import assert_never
from typing import final

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.standings import TeamStanding
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating import british_parliamentary
from tabbit.debating import debates
from tabbit.debating import wsdc
from tabbit.debating.elimination import BracketKind
from tabbit.debating.formats import Format
from tabbit.debating.results import Undecided
from tabbit.debating.rounds import DrawnInAdvance
from tabbit.debating.rounds import DrawSchedule
from tabbit.debating.rounds import RoundKind


@final
@dataclass(frozen=True, slots=True)
class PageLink:
    route: str
    label: str


def list_pages_of_format(format_: Format, schedule: DrawSchedule) -> list[PageLink]:
    match format_:
        case Format.BRITISH_PARLIAMENTARY:
            return []
        case Format.WSDC:
            regulations = PageLink(
                "regulations_page",
                "Choose how rounds are drawn and ballots are counted",
            )
            if schedule != DrawnInAdvance():
                return [regulations]
            every_draw = PageLink(
                "preliminary_draw_page",
                "Draw for every preliminary round",
            )
            return [every_draw, regulations]
        case _:  # pragma: no cover
            assert_never(format_)


def list_result_pages(details: DebateDetails, format_: Format) -> list[PageLink]:
    page = name_result_page(format_, details.round.kind)
    match details.debate:
        case wsdc.PreliminaryDebate(outcome=wsdc.Forfeit()):
            return []
        case wsdc.EliminationDebateBeforeToss() if not details.is_decided:
            return [
                PageLink("toss_page", "Enter toss"),
                PageLink(page, "Enter walkover"),
            ]
        case (
            british_parliamentary.PreliminaryDebate()
            | british_parliamentary.EliminationDebate()
            | wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            label = "Correct result" if details.is_decided else "Enter result"
            return [PageLink(page, label)]
        case _:  # pragma: no cover
            assert_never(details.debate)


def name_result_page(format_: Format, kind: RoundKind) -> str:
    match format_, kind:
        case Format.BRITISH_PARLIAMENTARY, RoundKind.PRELIMINARY:
            return "british_parliamentary_preliminary_result_page"
        case Format.BRITISH_PARLIAMENTARY, RoundKind.ELIMINATION:
            return "british_parliamentary_elimination_result_page"
        case Format.WSDC, _:
            return "wsdc_result_page"
        case _:  # pragma: no cover
            assert_never((format_, kind))


def describe_results(debate: debates.Debate) -> dict[int, str]:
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
            return {
                team_id: won if team_id in advancing else lost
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
        case _:  # pragma: no cover
            assert_never(debate)


def list_unopposed_teams(details: DebateDetails) -> list[TeamDetails]:
    """List the teams with nobody to debate, as their opponent has withdrawn."""
    match details.debate.outcome:
        case wsdc.Forfeit(withdrawn=withdrawn):
            return [team for team in details.teams.values() if team.id not in withdrawn]
        case _:
            return []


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
            return (
                f"{_count_ballots(result)}{votes}, {round_average(result.score)} points"
            )
        case wsdc.WalkoverTeamResult():
            return f"{_count_ballots(result)} by walkover"
        case wsdc.UnopposedTeamResult():
            return "opponent withdrew"
        case _:  # pragma: no cover
            assert_never(result)


def _count_ballots(result: wsdc.SettledTeamResult) -> str:
    verb = "won" if result.has_won else "lost"
    return f"{verb} {result.ballots_for}-{result.ballots_against}"


def round_average(average: Fraction) -> str:
    return f"{average:.2f}"


def describe_scores(standing: TeamStanding) -> dict[str, str]:
    """Say what a team is ranked by, in order of importance."""
    match standing:
        case british_parliamentary.TeamStanding(score=score):
            return {
                "Team points": str(score.team_points),
                "Speaker points": str(score.speaker_points),
                "Firsts": str(score.firsts),
                "Seconds": str(score.seconds),
                "Draw strength": str(score.draw_strength),
            }
        case wsdc.TeamStanding(score=score, pending_forfeits=pending):
            waiting = "" if pending == 0 else f" (forfeits still to count: {pending})"
            return {
                "Wins": f"{score.wins}{waiting}",
                "Ballots": f"{round(score.ballots, 2):g}",
                "Average team score": round_average(score.average_score),
            }
        case _:  # pragma: no cover
            assert_never(standing)


def name_overall_score(format_: Format) -> str:
    match format_:
        case Format.BRITISH_PARLIAMENTARY:
            return "Total"
        case Format.WSDC:
            return "Average"
        case _:  # pragma: no cover
            assert_never(format_)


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
