"""The errors that the API responds with, as RFC 9457 problem details."""

import functools
import http
import operator
from collections.abc import Collection
from collections.abc import Mapping
from typing import Literal
from typing import Self
from typing import final

from fastapi import Response
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating import judges
from tabbit.debating import panels
from tabbit.debating.judges import JudgeId
from tabbit.http.api.schemas.announcement import Changes
from tabbit.http.api.schemas.breaks import NotReadyCategory
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.panel import CurrentPlace
from tabbit.http.api.schemas.panel import place_from_domain
from tabbit.http.api.schemas.proposal import Proposal

# https://fastapi.tiangolo.com/advanced/additional-responses/
type APIRouterResponses = dict[str | int, dict[str, object]]


@final
class Problem(BaseModel):
    """An error that the HTTP status code describes in full."""

    model_config = ConfigDict(
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )

    type: Literal["about:blank"] = "about:blank"
    title: str = Field(
        description="The name of the status code.",
        examples=["Not Found"],
    )
    status: int = Field(examples=[http.HTTPStatus.NOT_FOUND.value])
    detail: str = Field(
        description="What went wrong, for a person to read.",
        examples=["Round not found."],
    )


@final
class InvalidInput(BaseModel):
    """One thing that is wrong with a request."""

    model_config = ConfigDict(frozen=True)

    loc: list[str | int] = Field(
        description="The part of the request, then the path to the value in it.",
        examples=[["body", "name"]],
    )
    msg: str = Field(
        description="What is wrong, for a person to read.",
        examples=["Field required"],
    )
    type: str = Field(examples=["missing"])


@final
class InvalidRequest(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )

    type: Literal["/problems/invalid-request"] = "/problems/invalid-request"
    title: str = (
        "The request is missing something, or has something that is not allowed."
    )
    status: Literal[http.HTTPStatus.UNPROCESSABLE_CONTENT] = (
        http.HTTPStatus.UNPROCESSABLE_CONTENT
    )
    errors: list[InvalidInput]


class Refusal(BaseModel):
    """A request that the tournament, as it is now, does not allow.

    `type` says why and never changes, so a program can act on it. `title` says the
    same to a person, and its wording can change.
    """

    model_config = ConfigDict(
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )

    type: str
    title: str
    status: Literal[http.HTTPStatus.CONFLICT] = http.HTTPStatus.CONFLICT


@final
class RefusalError(Exception):
    def __init__(self, refusal: Refusal) -> None:
        super().__init__()
        self.refusal = refusal


@final
class NameTaken(Refusal):
    type: Literal["/problems/name-taken"] = "/problems/name-taken"
    title: str = "The name is already taken in this tournament."


@final
class SlugTaken(Refusal):
    type: Literal["/problems/slug-taken"] = "/problems/slug-taken"
    title: str = "A tournament with this slug already exists."


@final
class SequenceTaken(Refusal):
    type: Literal["/problems/sequence-taken"] = "/problems/sequence-taken"
    title: str = "The sequence is already taken in this tournament."


@final
class TournamentNotFound(Refusal):
    type: Literal["/problems/tournament-not-found"] = "/problems/tournament-not-found"
    title: str = "The tournament does not exist."


@final
class RoundNotFound(Refusal):
    type: Literal["/problems/round-not-found"] = "/problems/round-not-found"
    title: str = "The round does not exist."


@final
class TeamNotFound(Refusal):
    type: Literal["/problems/team-not-found"] = "/problems/team-not-found"
    title: str = "The team does not exist."


@final
class InstitutionNotFound(Refusal):
    type: Literal["/problems/institution-not-found"] = "/problems/institution-not-found"
    title: str = "The institution is not in the tournament."


@final
class SpeakersNotFound(Refusal):
    type: Literal["/problems/speakers-not-found"] = "/problems/speakers-not-found"
    title: str = "Some of the speakers are not in the tournament."
    speaker_ids: list[int] = Field(
        description="The IDs of those speakers.",
        examples=[[1, 2]],
    )


@final
class JudgesNotFound(Refusal):
    type: Literal["/problems/judges-not-found"] = "/problems/judges-not-found"
    title: str = "Some of the judges are not in the tournament."
    judge_ids: list[int] = Field(
        description="The IDs of those judges.",
        examples=[[1, 2]],
    )


@final
class RoomOrderMismatch(Refusal):
    type: Literal["/problems/room-order-mismatch"] = "/problems/room-order-mismatch"
    title: str = "The order must have all of the tournament's rooms, and no others."


@final
class RoundDrawn(Refusal):
    type: Literal["/problems/round-drawn"] = "/problems/round-drawn"
    title: str = "The round already has debates."


@final
class LaterRoundDrawn(Refusal):
    type: Literal["/problems/later-round-drawn"] = "/problems/later-round-drawn"
    title: str = "A later round already has debates."


@final
class EarlierRoundUnfinished(Refusal):
    type: Literal["/problems/earlier-round-unfinished"] = (
        "/problems/earlier-round-unfinished"
    )
    title: str = "Every earlier round needs a draw and all of its ballots."


@final
class RoundFinished(Refusal):
    type: Literal["/problems/round-finished"] = "/problems/round-finished"
    title: str = "Every debate in the round already has a ballot."


@final
class RoundHasBallots(Refusal):
    type: Literal["/problems/round-has-ballots"] = "/problems/round-has-ballots"
    title: str = "The round has ballots."


@final
class TeamsDoNotFillDebates(Refusal):
    type: Literal["/problems/teams-do-not-fill-debates"] = (
        "/problems/teams-do-not-fill-debates"
    )
    title: str = "The available teams do not fill a whole number of debates."
    team_count: int = Field(
        description="How many teams are available for the round.",
        examples=[6],
    )
    teams_per_debate: int = Field(
        description="How many teams each debate needs.",
        examples=[4],
    )


@final
class RoundHasJudges(Refusal):
    type: Literal["/problems/round-has-judges"] = "/problems/round-has-judges"
    title: str = "The round has judges on its debates."


@final
class JudgeOnDebate(Refusal):
    type: Literal["/problems/judge-on-debate"] = "/problems/judge-on-debate"
    title: str = "The judge is on a debate."


@final
class SameJudge(Refusal):
    type: Literal["/problems/same-judge"] = "/problems/same-judge"
    title: str = "A judge cannot have a conflict with themselves."


@final
class TeamInDraw(Refusal):
    type: Literal["/problems/team-in-draw"] = "/problems/team-in-draw"
    title: str = "The team is in a draw."


@final
class SpeakerHasSpoken(Refusal):
    type: Literal["/problems/speaker-has-spoken"] = "/problems/speaker-has-spoken"
    title: str = "The speaker has given a speech."


@final
class RoomInDraw(Refusal):
    type: Literal["/problems/room-in-draw"] = "/problems/room-in-draw"
    title: str = "The room is in a draw."


@final
class InstitutionInUse(Refusal):
    type: Literal["/problems/institution-in-use"] = "/problems/institution-in-use"
    title: str = (
        "A speaker or judge is from the institution, or has a conflict with it."
    )


@final
class ConflictKindInUse(Refusal):
    type: Literal["/problems/conflict-kind-in-use"] = "/problems/conflict-kind-in-use"
    title: str = "A recorded conflict is of this kind."


@final
class JudgesElsewhere(Refusal):
    type: Literal["/problems/judges-elsewhere"] = "/problems/judges-elsewhere"
    title: str = "Some of the judges are not where their moves start."
    places: list[CurrentPlace] = Field(description="Where each of those judges is.")

    @classmethod
    def from_domain(cls, places: Mapping[JudgeId, panels.Place]) -> Self:
        return cls(
            places=[
                CurrentPlace(
                    judge_id=judge_id,
                    place=place_from_domain(places[judge_id]),
                )
                for judge_id in sorted(places)
            ],
        )


@final
class ChairTaken(Refusal):
    type: Literal["/problems/chair-taken"] = "/problems/chair-taken"
    title: str = "A debate would have more than one chair."
    debate_ids: list[int] = Field(
        description="The IDs of the debates that would have more than one chair.",
        examples=[[1, 2]],
    )


@final
class JudgesUnavailable(Refusal):
    type: Literal["/problems/judges-unavailable"] = "/problems/judges-unavailable"
    title: str = "Some of the judges are not available for the round."
    judge_ids: list[int] = Field(
        description="The IDs of those judges.",
        examples=[[1, 2]],
    )


@final
class JudgesHaveFeedback(Refusal):
    type: Literal["/problems/judges-have-feedback"] = "/problems/judges-have-feedback"
    title: str = (
        "Some of the judges have given or received feedback in the debate that "
        "they would leave."
    )
    judge_ids: list[int] = Field(
        description="The IDs of those judges.",
        examples=[[1, 2]],
    )


@final
class ConflictsNotAccepted(Refusal):
    type: Literal["/problems/conflicts-not-accepted"] = (
        "/problems/conflicts-not-accepted"
    )
    title: str = "A judge would join a debate without their conflicts accepted."
    conflicts: list[Conflict] = Field(
        description="Every conflict that the request has to accept.",
    )

    @classmethod
    def from_domain(cls, conflicts: Collection[judges.Conflict]) -> Self:
        return cls(conflicts=[conflict_from_domain(conflict) for conflict in conflicts])


@final
class ConflictsNotFound(Refusal):
    type: Literal["/problems/conflicts-not-found"] = "/problems/conflicts-not-found"
    title: str = "A judge does not have one of the conflicts that the request accepts."
    judge_ids: list[int] = Field(
        description="The IDs of the judges who do not have one of those conflicts.",
        examples=[[1, 2]],
    )


@final
class RoomShortage(Refusal):
    type: Literal["/problems/room-shortage"] = "/problems/room-shortage"
    title: str = "Each debate needs a room, and too few are available."
    missing_rooms: int = Field(
        description="How many more rooms must be available.",
        examples=[2],
    )


@final
class DebatesNotInDraw(Refusal):
    type: Literal["/problems/debates-not-in-draw"] = "/problems/debates-not-in-draw"
    title: str = "These are not the debates in the round's draw."


@final
class DrawChanged(Refusal):
    type: Literal["/problems/draw-changed"] = "/problems/draw-changed"
    title: str = "The draw is not as the request gives it."
    changes: Changes = Field(
        description="What has changed since the draw was as the request gives it.",
    )


@final
class ChangesOutOfDate(Refusal):
    type: Literal["/problems/changes-out-of-date"] = "/problems/changes-out-of-date"
    title: str = "These are not the changes since the draw was announced."
    changes: Changes = Field(description="The changes since the draw was announced.")


@final
class ProposalOutOfDate(Refusal):
    type: Literal["/problems/proposal-out-of-date"] = "/problems/proposal-out-of-date"
    title: str = "These are not the moves that are proposed now."
    proposal: Proposal = Field(description="What is proposed now.")


@final
class DebateHeld(Refusal):
    type: Literal["/problems/debate-held"] = "/problems/debate-held"
    title: str = "One of these debates has a ballot, so it cannot move."


@final
class RoomUnavailable(Refusal):
    type: Literal["/problems/room-unavailable"] = "/problems/room-unavailable"
    title: str = "The round cannot use one of these rooms."


@final
class RoomTaken(Refusal):
    type: Literal["/problems/room-taken"] = "/problems/room-taken"
    title: str = "Two debates would be in the same room."


@final
class BallotChanged(Refusal):
    type: Literal["/problems/ballot-changed"] = "/problems/ballot-changed"
    title: str = "This does not correct the latest revision of the ballot."


@final
class SpeakerNotOnTeam(Refusal):
    type: Literal["/problems/speaker-not-on-team"] = "/problems/speaker-not-on-team"
    title: str = "A speaker is not on the team that they spoke for."


@final
class BallotKindMismatch(Refusal):
    type: Literal["/problems/ballot-kind-mismatch"] = "/problems/ballot-kind-mismatch"
    title: str = (
        "A debate of a preliminary round takes a preliminary ballot, and one of an "
        "elimination round takes an elimination ballot."
    )


@final
class AdvancingCountMismatch(Refusal):
    type: Literal["/problems/advancing-count-mismatch"] = (
        "/problems/advancing-count-mismatch"
    )
    title: str = "A different number of teams advance from the debate."
    advancing_count: int = Field(
        description="How many teams advance from the debate.",
        examples=[2],
    )


@final
class EliminationRound(Refusal):
    type: Literal["/problems/elimination-round"] = "/problems/elimination-round"
    title: str = "A team is in an elimination round by breaking or advancing."


@final
class TagsNotFound(Refusal):
    type: Literal["/problems/tags-not-found"] = "/problems/tags-not-found"
    title: str = "Some of the tags are not in the tournament."
    tag_ids: list[int] = Field(
        description="The IDs of those tags.",
        examples=[[1, 2]],
    )


@final
class TagInUse(Refusal):
    type: Literal["/problems/tag-in-use"] = "/problems/tag-in-use"
    title: str = "A break category has a rule about the tag."


@final
class TeamBreaks(Refusal):
    type: Literal["/problems/team-breaks"] = "/problems/team-breaks"
    title: str = "The team is in a break."


@final
class RoundsNotFound(Refusal):
    type: Literal["/problems/rounds-not-found"] = "/problems/rounds-not-found"
    title: str = "Some of the rounds are not elimination rounds of the tournament."
    round_ids: list[int] = Field(
        description="The IDs of those rounds.",
        examples=[[1, 2]],
    )


@final
class BreakMade(Refusal):
    type: Literal["/problems/break-made"] = "/problems/break-made"
    title: str = "The break has been made, so its size cannot change."


@final
class BreakDrawn(Refusal):
    type: Literal["/problems/break-drawn"] = "/problems/break-drawn"
    title: str = "A round of the break category has debates."


@final
class RoundInDrawnBreak(Refusal):
    type: Literal["/problems/round-in-drawn-break"] = "/problems/round-in-drawn-break"
    title: str = "A break category has the round, and has debates in another round."


@final
class PreliminaryRoundUnfinished(Refusal):
    type: Literal["/problems/preliminary-round-unfinished"] = (
        "/problems/preliminary-round-unfinished"
    )
    title: str = "Every preliminary round needs a draw and all of its ballots."


@final
class EarlierBreakNotMade(Refusal):
    type: Literal["/problems/earlier-break-not-made"] = (
        "/problems/earlier-break-not-made"
    )
    title: str = "The break of every earlier category must be made first."


@final
class TooFewContenders(Refusal):
    type: Literal["/problems/too-few-contenders"] = "/problems/too-few-contenders"
    title: str = "Fewer teams can break than the size of the category."
    contender_count: int = Field(description="How many teams can break.", examples=[3])


@final
class BreakNotFromStandings(Refusal):
    type: Literal["/problems/break-not-from-standings"] = (
        "/problems/break-not-from-standings"
    )
    title: str = "These are not the best teams that can break, from the best."


@final
class TeamInDrawnBreak(Refusal):
    type: Literal["/problems/team-in-drawn-break"] = "/problems/team-in-drawn-break"
    title: str = (
        "A team is in the break of a later category that is drawn and forbids "
        "multiple breaks."
    )
    team_ids: list[int] = Field(
        description="The IDs of the teams that are in such a break.",
        examples=[[5]],
    )


@final
class RoundWithoutBreakCategory(Refusal):
    type: Literal["/problems/round-without-break-category"] = (
        "/problems/round-without-break-category"
    )
    title: str = "No break category has the round."


@final
class BreakRoundNotReady(Refusal):
    type: Literal["/problems/break-round-not-ready"] = "/problems/break-round-not-ready"
    title: str = "Some of the round's break categories cannot be drawn yet."
    not_ready: list[NotReadyCategory] = Field(
        description="Each category that cannot be drawn, and why.",
    )


@final
class TeamInMultipleDebates(Refusal):
    type: Literal["/problems/team-in-multiple-debates"] = (
        "/problems/team-in-multiple-debates"
    )
    title: str = "A team would be in the debates of more than one break category."
    team_ids: list[int] = Field(
        description="The IDs of the teams that would be in more than one debate.",
        examples=[[1, 2]],
    )


@final
class FeedbackNotTaken(Refusal):
    type: Literal["/problems/feedback-not-taken"] = "/problems/feedback-not-taken"
    title: str = "This debate takes no feedback from this giver on this judge."


def not_found_response(name: str) -> APIRouterResponses:
    title = name.capitalize()
    return {
        http.HTTPStatus.NOT_FOUND: {
            "model": Problem,
            "description": f"{title} not found.",
        },
    }


def conflict_response(
    refusal: type[Refusal],
    *other_refusals: type[Refusal],
) -> APIRouterResponses:
    """Describe the refusals of an operation, which `type` tells apart."""
    refusals = [refusal, *other_refusals]
    titles = [refusal.model_fields["title"].default for refusal in refusals]
    return {
        http.HTTPStatus.CONFLICT: {
            "model": functools.reduce(operator.or_, refusals),
            "description": "\n".join(f"- {title}" for title in titles),
        },
    }


@final
class ProblemResponse(Response):
    media_type = "application/problem+json"

    def __init__(
        self,
        problem: Problem | InvalidRequest | Refusal,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(problem.model_dump_json(), problem.status, headers)
