from typing import assert_never
from typing import final

from sqlalchemy import delete
from sqlalchemy import exists
from sqlalchemy import select
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.operations.round import TabbitLaterRoundDrawnError
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import DecidedEliminationDebate
from tabbit.debating.british_parliamentary import DecidedPreliminaryDebate
from tabbit.debating.british_parliamentary import PreliminaryBallot
from tabbit.debating.british_parliamentary import decide
from tabbit.exceptions import TabbitError


@final
class TabbitBallotChangedError(TabbitError):
    pass


@final
class TabbitSpeakerNotOnTeamError(TabbitError):
    pass


async def save_ballot(
    session: AsyncSession,
    details: DebateDetails,
    ballot: Ballot,
    *,
    revision: int,
) -> None:
    """Save the ballot for a debate. Saving the same ballot again changes nothing.

    `details` must have been read in the same transaction. `revision` is the revision
    that this ballot corrects, 0 if it is the debate's first ballot.

    Raises:
        TabbitBallotKindError: If the ballot is not of the kind that the debate
            takes.
        TabbitAdvancingCountError: If the ballot does not name as many teams as
            advance from the debate.
        TabbitBallotChangedError: If the debate has a different revision.
        TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
            spoke for.
        TabbitLaterRoundDrawnError: If the category's next round has been drawn from
            the teams that advanced.
    """
    decided = decide(details.debate, ballot)
    if decided == details.debate:
        return
    if revision != details.ballot_revision:
        raise TabbitBallotChangedError

    match decided:
        case DecidedPreliminaryDebate():
            await _replace_speeches(session, details, decided.ballot)
        case DecidedEliminationDebate():
            await _replace_advancing_teams(session, details, decided)
        case _:  # pragma: no cover
            assert_never(decided)
    await session.execute(
        update(models.Debate)
        .where(models.Debate.id == details.id)
        .values(ballot_revision=revision + 1),
    )


async def _replace_speeches(
    session: AsyncSession,
    details: DebateDetails,
    ballot: PreliminaryBallot,
) -> None:
    for position, pair in ballot.speeches.items():
        speaker_ids = {speaker.id for speaker in details.teams[position].speakers}
        if any(speech.speaker_id not in speaker_ids for speech in pair):
            raise TabbitSpeakerNotOnTeamError

    await session.execute(
        delete(models.Speech).where(models.Speech.debate_id == details.id),
    )
    session.add_all(
        models.Speech(
            debate_id=details.id,
            team_id=details.teams[position].id,
            sequence=sequence,
            speaker_id=speech.speaker_id,
            points=speech.points,
        )
        for position, pair in ballot.speeches.items()
        for sequence, speech in enumerate(pair, start=1)
    )


async def _replace_advancing_teams(
    session: AsyncSession,
    details: DebateDetails,
    decided: DecidedEliminationDebate,
) -> None:
    break_debate = await session.get_one(models.BreakDebate, details.id)
    is_next_round_drawn = await session.scalars(
        select(
            exists().where(
                models.BreakDebate.break_category_id == break_debate.break_category_id,
                models.BreakDebate.round_id == models.Round.id,
                models.Round.sequence > details.round.sequence,
            ),
        ),
    )
    if is_next_round_drawn.one():
        raise TabbitLaterRoundDrawnError

    await session.execute(
        delete(models.AdvancingTeam).where(
            models.AdvancingTeam.debate_id == details.id,
        ),
    )
    session.add_all(
        models.AdvancingTeam(debate_id=details.id, team_id=team_id)
        for team_id in decided.advancing_team_ids()
    )
