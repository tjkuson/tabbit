"""What the pages for a panel's ballots have in common."""

from collections.abc import Mapping
from collections.abc import Sequence
from fractions import Fraction
from typing import Literal
from typing import assert_never

from tabbit.database.schemas.debate import DebateDetails
from tabbit.database.schemas.judge import Judge
from tabbit.database.schemas.team import TeamDetails
from tabbit.debating.ballots import JudgeBallot
from tabbit.debating.ballots import TabbitTiedBallotError
from tabbit.debating.ballots import TabbitVoteNotInMarksError
from tabbit.debating.ballots import TeamMarks
from tabbit.debating.formats import AnySide
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.marks import MarkRange
from tabbit.debating.positions import ByPosition
from tabbit.debating.speeches import Speech
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.results.typed_results import Refused

type Choice = PositiveInt64 | Literal[""]

NotAllowed = sentinel("NotAllowed")


def list_judges_with_vote(
    judges: Sequence[Judge],
    details: DebateDetails,
) -> list[Judge]:
    """List the judges who give a ballot in a debate, from the chair down."""
    return [
        judge
        for role in JudgeRole
        for judge in judges
        if role.has_vote and details.judge_roles.get(JudgeId(judge.id)) == role
    ]


def read_ballot[Side: AnySide, Marks: TeamMarks](
    judge: str,
    debate: DebateDetails,
    vote: Choice,
    marks: ByPosition[Side, Marks],
) -> JudgeBallot[Side, Marks] | Refused:
    """Check that the winner on a judge's ballot is the team with more marks.

    `vote` has the ID of that team.
    """
    sides = {debate.teams[side].id: side for side in marks.values}
    if vote == "" or vote not in sides:
        return Refused([f"The ballot of {judge} needs a winner."])

    side = sides[vote]
    try:
        return JudgeBallot.handed_in(side, marks)
    except TabbitTiedBallotError:
        return Refused([f"{judge} gives both teams the same total."])
    except TabbitVoteNotInMarksError:
        winner = debate.teams[side].name
        loser = debate.teams[side.other].name
        return Refused([f"{judge} votes for {winner}, but gives {loser} more marks."])


def describe_ballot[Side: AnySide, Marks: TeamMarks](
    debate: DebateDetails,
    marks: Mapping[int, Marks],
    ballot: JudgeBallot[Side, Marks] | Refused,
) -> str:
    """Say what a ballot comes to. `marks` only has the teams with all of theirs."""
    totals = [
        f"{team.name} {marks[team.id].total:g}"
        if team.id in marks
        else f"{team.name} not finished"
        for team in debate.teams.values()
    ]
    match ballot:
        case JudgeBallot(vote=vote):
            return f"{', '.join(totals)}, votes for {debate.teams[vote].name}"
        case Refused():
            return f"{', '.join(totals)}, no vote"
        case _:  # pragma: no cover
            assert_never(ballot)


def list_judge_changes(
    typed: Mapping[int, str | None],
    with_vote: Sequence[Judge],
    names: Mapping[int, str],
) -> list[str]:
    """Say who lost a vote after a page was opened, and who was given one.

    `typed` has the ballot of each judge that the page showed, in words, or nothing for
    one that was left blank. `names` has every judge in the tournament, by ID.
    """
    changes = []
    for judge_id in sorted(typed.keys() - {judge.id for judge in with_vote}):
        name = names.get(judge_id, "A judge who was deleted")
        ballot = typed[judge_id]
        if ballot is None:
            changes.append(f"{name} no longer has a vote in this debate.")
        else:
            changes.append(
                f"{name} no longer has a vote in this debate, so their ballot is left "
                f"out: {ballot}.",
            )
    changes.extend(
        f"{judge.name} was given a vote after you opened the page."
        for judge in with_vote
        if judge.id not in typed
    )
    return changes


def name_judge(judge_id: Choice, judges: Sequence[Judge]) -> str:
    for judge in judges:
        if judge.id == judge_id:
            return judge.name
    return "nobody"


def keep_speakers(
    chosen: Mapping[Speech, Choice],
    team: TeamDetails,
) -> dict[Speech, int]:
    """Give the choices that are one of the team's speakers."""
    return {
        speech: choice
        for speech, choice in chosen.items()
        if choice != "" and choice in team.speaker_ids
    }


def read_mark(typed: str, allowed: MarkRange) -> Fraction | NotAllowed:
    """Read a mark. Some keyboards for numbers have a decimal comma and no point."""
    try:
        mark = Fraction(float(typed.replace(",", ".")))
    except ValueError, OverflowError:
        return NotAllowed
    return mark if allowed.allows(mark) else NotAllowed
