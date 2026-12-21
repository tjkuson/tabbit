from typing import final

from sqlalchemy import delete
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from tabbit.database import models
from tabbit.database.schemas.debate import DebateDetails
from tabbit.debating.british_parliamentary import Ballot
from tabbit.debating.british_parliamentary import DecidedDebate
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

    Args:
        session: The database session to use for the operation.
        details: The debate, read in the same transaction.
        ballot: The ballot to save.
        revision: The revision that this ballot corrects, 0 if it is the debate's
            first ballot.

    Raises:
        TabbitBallotChangedError: If the debate has a different revision, which
            saving would silently undo.
        TabbitSpeakerNotOnTeamError: If a speaker is not on the team that they
            spoke for.
    """
    debate = details.debate
    if isinstance(debate, DecidedDebate) and debate.ballot == ballot:
        return
    if revision != details.ballot_revision:
        raise TabbitBallotChangedError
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
    await session.execute(
        update(models.Debate)
        .where(models.Debate.id == details.id)
        .values(ballot_revision=revision + 1),
    )
