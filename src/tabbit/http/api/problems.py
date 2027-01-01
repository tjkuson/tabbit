"""The errors that the API responds with, as RFC 9457 problem details."""

import functools
import http
import operator
from collections.abc import Collection
from collections.abc import Mapping
from typing import Annotated
from typing import Literal
from typing import Self
from typing import final

from fastapi import Response
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.debating import judges
from tabbit.debating import panels
from tabbit.debating.formats import australs
from tabbit.debating.judges import JudgeId
from tabbit.debating.speeches import Speech
from tabbit.http.api.schemas.announcement import Changes
from tabbit.http.api.schemas.breaks import BreakProposal
from tabbit.http.api.schemas.breaks import NotReadyCategory
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.panel import CurrentPlace
from tabbit.http.api.schemas.panel import place_from_domain
from tabbit.http.api.schemas.positions import AustralsSide
from tabbit.http.api.schemas.proposal import Proposal
from tabbit.http.api.schemas.regulations import MarkRange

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
        description=(
            "The part of the request, then the path to the value in it. Where a value "
            "can be of several kinds, the kind comes before the field."
        ),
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
class OtherFormat(Refusal):
    type: Literal["/problems/other-format"] = "/problems/other-format"
    title: str = "The regulations are for a format that is not the tournament's."


@final
class PositionsNotInFormat(Refusal):
    type: Literal["/problems/positions-not-in-format"] = (
        "/problems/positions-not-in-format"
    )
    title: str = "The tournament's format has other positions."


@final
class EvenPanel(Refusal):
    type: Literal["/problems/even-panel"] = "/problems/even-panel"
    title: str = "A panel must have an odd number of judges with a vote."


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
class DebateNotFound(Refusal):
    type: Literal["/problems/debate-not-found"] = "/problems/debate-not-found"
    title: str = "The debate does not exist."


@final
class TeamNotFound(Refusal):
    type: Literal["/problems/team-not-found"] = "/problems/team-not-found"
    title: str = "The team does not exist."


@final
class TeamsNotFound(Refusal):
    type: Literal["/problems/teams-not-found"] = "/problems/teams-not-found"
    title: str = "Some of the teams are not in the tournament."
    team_ids: list[int] = Field(
        description="The IDs of those teams.",
        examples=[[1, 2]],
    )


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
    title: str = "Every earlier round needs a draw and all of its results."


@final
class RoundFinished(Refusal):
    type: Literal["/problems/round-finished"] = "/problems/round-finished"
    title: str = "Every debate in the round has been held or forfeited."


@final
class RoundHasResults(Refusal):
    type: Literal["/problems/round-has-results"] = "/problems/round-has-results"
    title: str = "The round has results."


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
    title: str = "The judge is on a debate, or was absent from one that has a result."


@final
class ConflictKindNotFound(Refusal):
    type: Literal["/problems/conflict-kind-not-found"] = (
        "/problems/conflict-kind-not-found"
    )
    title: str = "The kind of conflict is not in the tournament."


@final
class ConflictAlreadyRecorded(Refusal):
    type: Literal["/problems/conflict-already-recorded"] = (
        "/problems/conflict-already-recorded"
    )
    title: str = "The two have a conflict of this kind already."


@final
class TeamInDraw(Refusal):
    type: Literal["/problems/team-in-draw"] = "/problems/team-in-draw"
    title: str = "The team is in a draw."


@final
class SpeakerHasSpoken(Refusal):
    type: Literal["/problems/speaker-has-spoken"] = "/problems/speaker-has-spoken"
    title: str = "A result names the speaker."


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
        "Some of the judges have given or received feedback in a debate that they "
        "would leave."
    )
    judge_ids: list[int] = Field(
        description="The IDs of those judges.",
        examples=[[1, 2]],
    )


@final
class JudgesHaveBallots(Refusal):
    type: Literal["/problems/judges-have-ballots"] = "/problems/judges-have-ballots"
    title: str = (
        "Some of the judges have given ballots in the debate where they would lose "
        "their vote, or the chair in which they settled it."
    )
    judge_ids: list[int] = Field(
        description="The IDs of those judges.",
        examples=[[1, 2]],
    )


@final
class BallotsEntered(Refusal):
    type: Literal["/problems/ballots-entered"] = "/problems/ballots-entered"
    title: str = "A judge who is not in a debate's result would get a vote in it."
    debate_ids: list[int] = Field(
        description=(
            "The IDs of those debates. Once a debate's result is deleted, any judge can "
            "get a vote in it."
        ),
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
    title: str = "Some of the debates are not in the round's draw."


@final
class DrawChanged(Refusal):
    type: Literal["/problems/draw-changed"] = "/problems/draw-changed"
    title: str = "The draw is not as the request gives it."
    changes: Changes = Field(
        description="What has changed since the draw was as the request gives it.",
    )


@final
class ProposalOutOfDate(Refusal):
    type: Literal["/problems/proposal-out-of-date"] = "/problems/proposal-out-of-date"
    title: str = "These are not the moves that are proposed now."
    proposal: Proposal = Field(description="What is proposed now.")


@final
class DebateHeld(Refusal):
    type: Literal["/problems/debate-held"] = "/problems/debate-held"
    title: str = (
        "One of these debates has a result, so it keeps its room and its teams."
    )


@final
class RoomUnavailable(Refusal):
    type: Literal["/problems/room-unavailable"] = "/problems/room-unavailable"
    title: str = "The round cannot use one of these rooms."


@final
class RoomTaken(Refusal):
    type: Literal["/problems/room-taken"] = "/problems/room-taken"
    title: str = "Two debates would be in the same room."


@final
class DebateChanged(Refusal):
    type: Literal["/problems/debate-changed"] = "/problems/debate-changed"
    title: str = "The debate has changed since the revision that the request names."


@final
class SpeakerNotOnTeam(Refusal):
    type: Literal["/problems/speaker-not-on-team"] = "/problems/speaker-not-on-team"
    title: str = "A speaker is not on the team that they spoke for."


@final
class JudgesWithoutVote(Refusal):
    type: Literal["/problems/judges-without-vote"] = "/problems/judges-without-vote"
    title: str = "Some of the judges are not on the debate, or are trainees in it."
    judge_ids: list[int] = Field(
        description=(
            "The IDs of those judges. One who was absent and has left the debate can "
            "be left out."
        ),
        examples=[[1, 2]],
    )


@final
class JudgesWithoutBallot(Refusal):
    type: Literal["/problems/judges-without-ballot"] = "/problems/judges-without-ballot"
    title: str = "Some of the judges with a vote in the debate have no ballot."
    judge_ids: list[int] = Field(
        description=(
            "The IDs of those judges. One who did not come can be taken off the debate, "
            "or in WSDC, named as absent."
        ),
        examples=[[1, 2]],
    )


@final
class VotesLevel(Refusal):
    type: Literal["/problems/votes-level"] = "/problems/votes-level"
    title: str = "The votes are level, and nobody is in the chair to settle them."


@final
class RefusedMark(BaseModel):
    model_config = ConfigDict(frozen=True)

    judge_id: int = Field(examples=[42])
    side: AustralsSide
    speech: Speech
    mark: float = Field(examples=[81])
    allowed: MarkRange = Field(description="What the judge can give that speech.")

    @classmethod
    def from_domain(cls, refused: australs.RefusedMark) -> Self:
        return cls(
            judge_id=refused.judge_id,
            side=refused.side,
            speech=refused.speech,
            mark=float(refused.mark),
            allowed=MarkRange.from_domain(refused.allowed),
        )


@final
class MarksNotAllowed(Refusal):
    type: Literal["/problems/marks-not-allowed"] = "/problems/marks-not-allowed"
    title: str = "Some marks are not ones that the tournament's regulations allow."
    marks: list[RefusedMark]


@final
class IronPersonTeam(Refusal):
    type: Literal["/problems/iron-person-team"] = "/problems/iron-person-team"
    title: str = "Each team needs all of its speakers in an elimination round."
    team_ids: list[int] = Field(
        description="The IDs of the teams that had fewer.",
        examples=[[1]],
    )


@final
class DebateHasFeedback(Refusal):
    type: Literal["/problems/debate-has-feedback"] = "/problems/debate-has-feedback"
    title: str = "Somebody has given feedback on the debate, so it was held."


@final
class TeamWithdrew(Refusal):
    type: Literal["/problems/team-withdrew"] = "/problems/team-withdrew"
    title: str = "A team withdrew from the tournament before the debate."


@final
class DebateCannotBeMissed(Refusal):
    type: Literal["/problems/debate-cannot-be-missed"] = (
        "/problems/debate-cannot-be-missed"
    )
    title: str = (
        "The team would miss a debate that has a result or feedback, or that the "
        "format does not let it forfeit."
    )


@final
class RoundMissedByTeam(Refusal):
    type: Literal["/problems/round-missed-by-team"] = "/problems/round-missed-by-team"
    title: str = "The round is the first that a team misses after withdrawing."


@final
class DrawMethodInUse(Refusal):
    type: Literal["/problems/draw-method-in-use"] = "/problems/draw-method-in-use"
    title: str = "A preliminary round is already drawn in another way."


@final
class BallotCountInUse(Refusal):
    type: Literal["/problems/ballot-count-in-use"] = "/problems/ballot-count-in-use"
    title: str = (
        "An elimination round has teams that were ranked by how ballots are counted "
        "now."
    )


@final
class TotalsCannotDiffer(Refusal):
    type: Literal["/problems/totals-cannot-differ"] = "/problems/totals-cannot-differ"
    title: str = "Judges would have to give every team the same marks."


@final
class GivenMarksNotAllowed(Refusal):
    type: Literal["/problems/given-marks-not-allowed"] = (
        "/problems/given-marks-not-allowed"
    )
    title: str = "Judges have given marks that would not be on the scale."


@final
class BreakRuleInUse(Refusal):
    type: Literal["/problems/break-rule-in-use"] = "/problems/break-rule-in-use"
    title: str = "An elimination round has teams that broke by the current rules."


@final
class DebateWithoutWinner(Refusal):
    type: Literal["/problems/debate-without-winner"] = "/problems/debate-without-winner"
    title: str = "Both teams cannot be absent from an elimination debate."


@final
class SidesNotSet(Refusal):
    type: Literal["/problems/sides-not-set"] = "/problems/sides-not-set"
    title: str = "The teams have still to toss for their sides."


@final
class SidesDrawn(Refusal):
    type: Literal["/problems/sides-drawn"] = "/problems/sides-drawn"
    title: str = "The draw decides the sides in this debate, not a toss."


@final
class TeamsNotInDebate(Refusal):
    type: Literal["/problems/teams-not-in-debate"] = "/problems/teams-not-in-debate"
    title: str = "Some of these teams are not in the debate."


@final
class NoDrawInAdvance(Refusal):
    type: Literal["/problems/no-draw-in-advance"] = "/problems/no-draw-in-advance"
    title: str = "The tournament draws each round on its own."


@final
class DrawnInAdvance(Refusal):
    type: Literal["/problems/drawn-in-advance"] = "/problems/drawn-in-advance"
    title: str = "The tournament draws every preliminary round at once."


@final
class NoPreliminaryRounds(Refusal):
    type: Literal["/problems/no-preliminary-rounds"] = "/problems/no-preliminary-rounds"
    title: str = "The tournament has no preliminary rounds."


@final
class TeamsChangeBetweenRounds(Refusal):
    type: Literal["/problems/teams-change-between-rounds"] = (
        "/problems/teams-change-between-rounds"
    )
    title: str = "Some teams are available for only some of the preliminary rounds."
    team_ids: list[int] = Field(
        description="The IDs of those teams.",
        examples=[[1, 2]],
    )


@final
class TooManyRounds(Refusal):
    type: Literal["/problems/too-many-rounds"] = "/problems/too-many-rounds"
    title: str = "Some teams would meet twice, because there are too many rounds."
    most: int = Field(
        description="How many rounds there can be.",
        examples=[9],
    )


@final
class TeamsUnseeded(Refusal):
    type: Literal["/problems/teams-unseeded"] = "/problems/teams-unseeded"
    title: str = "Some teams are in no seeding group, though others are in one."
    team_ids: list[int] = Field(
        description="The IDs of the teams in no seeding group.",
        examples=[[1, 2]],
    )


@final
class ResultKindMismatch(Refusal):
    type: Literal["/problems/result-kind-mismatch"] = "/problems/result-kind-mismatch"
    title: str = (
        "The result is not of the kind that the tournament's format takes in rounds "
        "of this kind."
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
class NobodyWins(Refusal):
    type: Literal["/problems/nobody-wins"] = "/problems/nobody-wins"
    title: str = "The debate ranks its teams, so a ruling cannot say that one wins."


@final
class EliminationRound(Refusal):
    type: Literal["/problems/elimination-round"] = "/problems/elimination-round"
    title: str = "A team is in an elimination round by breaking or advancing."


@final
class RoomsNotFound(Refusal):
    type: Literal["/problems/rooms-not-found"] = "/problems/rooms-not-found"
    title: str = "Some of the rooms are not in the tournament."
    room_ids: list[int] = Field(
        description="The IDs of those rooms.",
        examples=[[1, 2]],
    )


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
class NoPreparedRounds(Refusal):
    type: Literal["/problems/no-prepared-rounds"] = "/problems/no-prepared-rounds"
    title: str = "The tournament's format has no prepared rounds."


@final
class NoSeededRounds(Refusal):
    type: Literal["/problems/no-seeded-rounds"] = "/problems/no-seeded-rounds"
    title: str = "The tournament's format has no seeded rounds."


@final
class TeamInBreak(Refusal):
    """The break names it as breaking, passed over, or in a tie."""

    type: Literal["/problems/team-in-break"] = "/problems/team-in-break"
    title: str = "A break names the team, and has to be deleted first."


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
    title: str = "Every preliminary round needs a draw and all of its results."


@final
class EarlierBreakNotMade(Refusal):
    type: Literal["/problems/earlier-break-not-made"] = (
        "/problems/earlier-break-not-made"
    )
    title: str = "The break of every earlier category must be made first."


@final
class BreakSizeNotAllowed(Refusal):
    type: Literal["/problems/break-size-not-allowed"] = (
        "/problems/break-size-not-allowed"
    )
    title: str = "The tournament's format has no break of this size."


@final
class TooFewContenders(Refusal):
    type: Literal["/problems/too-few-contenders"] = "/problems/too-few-contenders"
    title: str = "Fewer teams can break than the size of the category."
    contender_count: int = Field(description="How many teams can break.", examples=[3])


@final
class BreakProposalOutOfDate(Refusal):
    type: Literal["/problems/break-proposal-out-of-date"] = (
        "/problems/break-proposal-out-of-date"
    )
    title: str = "This is not the break that is proposed now."
    proposal: BreakProposal = Field(description="What is proposed now.")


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
class BreaksOutOfDate(Refusal):
    type: Literal["/problems/breaks-out-of-date"] = "/problems/breaks-out-of-date"
    title: str = (
        "Some of the breaks no longer follow the standings and the tournament's rules."
    )
    break_category_ids: list[int] = Field(
        description=(
            "The IDs of the categories. An earlier category than the round's is here if "
            "one of those leaves out the teams that break in it. Make each break again, "
            "or give the break as it is now in `kept_breaks`."
        ),
        examples=[[42]],
    )


@final
class TeamInMultipleDebates(Refusal):
    type: Literal["/problems/team-in-multiple-debates"] = (
        "/problems/team-in-multiple-debates"
    )
    title: str = "A team would be in more than one debate."
    team_ids: list[int] = Field(
        description="The IDs of the teams that would be in more than one debate.",
        examples=[[1, 2]],
    )


@final
class FeedbackNotTaken(Refusal):
    type: Literal["/problems/feedback-not-taken"] = "/problems/feedback-not-taken"
    title: str = "This debate takes no feedback from this giver on this judge."


@final
class FeedbackAlreadyGiven(Refusal):
    type: Literal["/problems/feedback-already-given"] = (
        "/problems/feedback-already-given"
    )
    title: str = "The giver has given feedback on this judge in the debate already."


@final
class GiverNotInDebate(Refusal):
    type: Literal["/problems/giver-not-in-debate"] = "/problems/giver-not-in-debate"
    title: str = "The team or judge who gives the feedback is not in the debate."


@final
class JudgeNotOnDebate(Refusal):
    type: Literal["/problems/judge-not-on-debate"] = "/problems/judge-not-on-debate"
    title: str = "The judge whom the feedback is on is not on the debate."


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
    model = functools.reduce(operator.or_, refusals)
    if len(other_refusals) > 0:
        by_type = Field(discriminator="type")
        model = Annotated[model, by_type]  # ty: ignore[invalid-type-form]
    return {
        http.HTTPStatus.CONFLICT: {
            "model": model,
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
