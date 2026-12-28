import http
from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated
from typing import Final
from typing import assert_never
from typing import final

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Query
from fastapi import Request
from fastapi import Response

from tabbit.database.operations import standings as crud
from tabbit.database.operations import tag as tag_crud
from tabbit.database.schemas.round import RoundDetails
from tabbit.database.schemas.speaker import Speaker
from tabbit.database.schemas.standings import RankedSpeaker
from tabbit.database.schemas.tag import Tag
from tabbit.database.schemas.team import Team
from tabbit.database.schemas.tournament import Tournament
from tabbit.database.session import SessionDep
from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.debating.formats import TabbitNoRepliesError
from tabbit.debating.rounds import RoundKind
from tabbit.http.api.schemas.fields import PositiveInt64
from tabbit.http.views.dependencies import RoundsDep
from tabbit.http.views.dependencies import TournamentDep
from tabbit.http.views.formats import describe_scores
from tabbit.http.views.formats import name_overall_score
from tabbit.http.views.formats import name_result_page
from tabbit.http.views.formats import round_average
from tabbit.http.views.templating import templates

standings_router: Final = APIRouter(prefix="/tournaments/{slug}")


async def _list_tags(tournament: TournamentDep, session: SessionDep) -> list[Tag]:
    return await tag_crud.list_tags(session, tournament.id)


type TagsDep = Annotated[list[Tag], Depends(_list_tags)]


async def _list_ticked_tags(
    tags: TagsDep,
    tag_ids: Annotated[frozenset[PositiveInt64], Query()] = frozenset(),
) -> list[Tag]:
    if not tag_ids.issubset(tag.id for tag in tags):
        raise HTTPException(http.HTTPStatus.NOT_FOUND)

    return [tag for tag in tags if tag.id in tag_ids]


type TickedTagsDep = Annotated[list[Tag], Depends(_list_ticked_tags)]


@final
@dataclass(frozen=True, slots=True)
class ShownSpeech:
    debate_id: int
    score: str


@final
@dataclass(frozen=True, slots=True)
class ShownSpeaker:
    """A row of the speaker standings, with the speech that counts in each round."""

    rank: int
    speaker: Speaker
    team: Team
    speech_by_round: Mapping[int, ShownSpeech]
    overall: str

    @classmethod
    def from_schema(cls, ranked: RankedSpeaker) -> ShownSpeaker:
        match ranked.standing:
            case british_parliamentary.SpeakerStanding(score=score):
                overall = str(score.total)
                speech_by_round = {
                    debate.round_id: ShownSpeech(debate.debate_id, str(points))
                    for debate, points in score.points_by_debate.items()
                }
            case wsdc.SpeakerStanding(score=score):
                overall = round_average(score.average)
                speech_by_round = {
                    debate.round_id: ShownSpeech(
                        debate.debate_id,
                        round_average(average),
                    )
                    for debate, average in score.score_by_debate.items()
                }
            case _:  # pragma: no cover
                assert_never(ranked.standing)
        return cls(
            rank=ranked.standing.rank,
            speaker=ranked.speaker,
            team=ranked.team,
            speech_by_round=speech_by_round,
            overall=overall,
        )


@standings_router.get("/team-standings")
async def team_standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    session: SessionDep,
) -> Response:
    standings = await crud.list_team_standings(session, tournament.id)
    return templates.TemplateResponse(
        request=request,
        name="team_standings.html",
        context={
            "tournament": tournament,
            "standings": standings,
            "scores": {
                entry.team.id: describe_scores(entry.standing) for entry in standings
            },
            "preliminary_rounds": [
                round_ for round_ in rounds if round_.kind == RoundKind.PRELIMINARY
            ],
        },
    )


@standings_router.get("/speaker-standings")
async def speaker_standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    tags: TagsDep,
    ticked_tags: TickedTagsDep,
    session: SessionDep,
) -> Response:
    standings = await crud.list_speaker_standings(
        session,
        tournament.id,
        frozenset(tag.id for tag in ticked_tags),
    )
    return templates.TemplateResponse(
        request=request,
        name="speaker_standings.html",
        context={
            **_speakers_context(tournament, rounds, standings),
            "page": "speaker_standings_page",
            "page_name": "Speaker standings",
            "tags": tags,
            "ticked_tags": ticked_tags,
        },
    )


@standings_router.get("/reply-standings")
async def reply_standings_page(
    request: Request,
    tournament: TournamentDep,
    rounds: RoundsDep,
    tags: TagsDep,
    ticked_tags: TickedTagsDep,
    session: SessionDep,
) -> Response:
    try:
        standings = await crud.list_reply_standings(
            session,
            tournament.id,
            frozenset(tag.id for tag in ticked_tags),
        )
    except TabbitNoRepliesError as exc:
        raise HTTPException(http.HTTPStatus.NOT_FOUND) from exc
    return templates.TemplateResponse(
        request=request,
        name="speaker_standings.html",
        context={
            **_speakers_context(tournament, rounds, standings),
            "page": "reply_standings_page",
            "page_name": "Reply standings",
            "tags": tags,
            "ticked_tags": ticked_tags,
        },
    )


def _speakers_context(
    tournament: Tournament,
    rounds: Sequence[RoundDetails],
    standings: Sequence[RankedSpeaker],
) -> dict[str, object]:
    return {
        "tournament": tournament,
        "speakers": [ShownSpeaker.from_schema(ranked) for ranked in standings],
        "overall_name": name_overall_score(tournament.format),
        "result_page": name_result_page(tournament.format, RoundKind.PRELIMINARY),
        "preliminary_rounds": [
            round_ for round_ in rounds if round_.kind == RoundKind.PRELIMINARY
        ],
    }
