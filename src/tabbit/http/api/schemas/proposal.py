from typing import Self
from typing import final

from pydantic import BaseModel
from pydantic import Field

from tabbit.debating import judges
from tabbit.debating import proposals
from tabbit.http.api.schemas.conflict import Conflict
from tabbit.http.api.schemas.conflict import conflict_from_domain
from tabbit.http.api.schemas.panel import AcceptedConflict
from tabbit.http.api.schemas.panel import Place
from tabbit.http.api.schemas.panel import Seat
from tabbit.http.api.schemas.panel import accepted_conflict_from_domain
from tabbit.http.api.schemas.panel import place_from_domain


@final
class ProposedMove(BaseModel):
    """A move that puts a free judge on the debate that is proposed for them."""

    judge_id: int = Field(examples=[42])
    origin: Place
    destination: Seat
    accepting: list[AcceptedConflict] = Field(
        description=(
            "Every conflict that the judge would have in the debate, with its "
            "speakers and with the other judges on it once every move is made."
        ),
    )

    @classmethod
    def from_domain(
        cls,
        judge_id: judges.JudgeId,
        proposed: proposals.ProposedSeat,
    ) -> Self:
        return cls(
            judge_id=judge_id,
            origin=place_from_domain(proposed.origin),
            destination=Seat.from_domain(proposed.seat),
            accepting=[
                accepted_conflict_from_domain(accepted)
                for accepted in proposed.accepting
            ],
        )


@final
class JudgedBefore(BaseModel):
    """A team that a judge would judge again."""

    judge_id: int = Field(examples=[42])
    team_id: int = Field(
        description="The ID of a team in the debate that is proposed for the judge.",
        examples=[42],
    )
    times: int = Field(
        description="How many of the team's debates in other rounds the judge is on.",
        examples=[1],
    )


@final
class PassedOver(BaseModel):
    """A free judge who is not proposed as the chair of a debate, and why.

    If neither list has a conflict, another chair lets more of the panels be full.
    """

    debate_id: int = Field(examples=[42])
    judge_id: int = Field(examples=[42])
    conflicts: list[Conflict] = Field(
        description=(
            "The conflicts that the judge would have as the debate's chair, with "
            "its speakers and with the other judges on its panel as proposed."
        ),
    )
    chair_conflicts_if_swapped: list[Conflict] = Field(
        description=(
            "The conflicts that the chair proposed for the debate would have as "
            "the chair of the debate proposed for the judge. It is empty unless "
            "both are proposed to chair."
        ),
    )

    @classmethod
    def from_domain(cls, passed_over: proposals.PassedOver) -> Self:
        return cls(
            debate_id=passed_over.debate_id,
            judge_id=passed_over.judge_id,
            conflicts=[
                conflict_from_domain(conflict) for conflict in passed_over.conflicts
            ],
            chair_conflicts_if_swapped=[
                conflict_from_domain(conflict)
                for conflict in passed_over.chair_conflicts_if_swapped
            ],
        )


@final
class Proposal(BaseModel):
    """A debate and a role for each judge who is free."""

    debate_ids_by_importance: list[list[int]] = Field(
        description=(
            "The debates that are still to be held, from the most important. In a "
            "preliminary round, that is the one whose teams have the most team "
            "points between them in British Parliamentary, or the most wins in WSDC. "
            "The debates of an elimination round are as important as each other. "
            "Those that are as important as each other are listed together, in the "
            "order of the tournament's list of rooms."
        ),
        examples=[[[42, 43], [44]]],
    )
    moves: list[ProposedMove] = Field(
        description="The moves that put the judges on their debates, in order of ID.",
    )
    judged_before: list[JudgedBefore] = Field(
        description=(
            "Each team that a judge would judge again, in order of the judge's ID "
            "and then the team's."
        ),
    )
    passed_over: list[PassedOver] = Field(
        description=(
            "For each debate still to be held that has no chair, the free judges "
            "whose highest role is chair. If a chair is proposed for the debate, "
            "only those with a higher score in the round are listed. Those "
            "proposed to chair a debate that is at least as important are left "
            "out. The debates are from the most important, and the judges of each "
            "are in order of ID."
        ),
    )
    left_out_judge_ids: list[int] = Field(
        description=(
            "The free judges who are proposed for no debate, in order of ID. For "
            "each debate still to be held, as its panel would be, they have a "
            'conflict at the level "never" or would make a panel even that has to '
            "be odd."
        ),
        examples=[[42]],
    )

    @classmethod
    def from_domain(cls, proposal: proposals.Proposal) -> Self:
        return cls(
            debate_ids_by_importance=[
                [*level] for level in proposal.to_hold_by_importance
            ],
            moves=[
                ProposedMove.from_domain(judge_id, proposed)
                for judge_id, proposed in proposal.seats.items()
            ],
            judged_before=[
                JudgedBefore(judge_id=judge_id, team_id=team_id, times=times)
                for judge_id, proposed in proposal.seats.items()
                for team_id, times in sorted(proposed.judged_before.items())
            ],
            passed_over=[
                PassedOver.from_domain(passed_over)
                for passed_over in proposal.passed_over
            ],
            left_out_judge_ids=[*proposal.left_out],
        )
