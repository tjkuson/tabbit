from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import breaks as db_schemas
from tabbit.debating import breaks
from tabbit.debating import elimination
from tabbit.debating.formats import australs
from tabbit.debating.formats import wsdc
from tabbit.http.api.schemas.fields import StrictPositiveInt64
from tabbit.http.api.schemas.standings import TeamStanding


class EligibleTeamBase(BaseModel):
    standing: TeamStanding


@final
class Contender(EligibleTeamBase):
    """An eligible team that can break in the category."""

    type: Literal["contender"]


@final
class Excluded(EligibleTeamBase):
    """An eligible team that has been excluded from the category's break.

    It may also break in an earlier category.
    """

    type: Literal["excluded"]


@final
class TooManySubstitutes(EligibleTeamBase):
    """An eligible team that cannot break, because of rule 7.1(c) of the WSDC.

    It has given more than one substitute speech in the preliminary rounds.
    """

    type: Literal["too_many_substitutes"]


@final
class TooManyIronPersonRounds(EligibleTeamBase):
    """An eligible team that cannot break, by the constitution of the Australs.

    One speaker gave two of its main speeches in more preliminary rounds than the
    tournament allows.
    """

    type: Literal["too_many_iron_person_rounds"]


@final
class IronPersonWithoutPermission(EligibleTeamBase):
    """An eligible team that cannot break, by the constitution of the Australs.

    One speaker gave two of its main speeches in a preliminary round, and nobody had
    given permission for that.
    """

    type: Literal["iron_person_without_permission"]


@final
class Withdrew(EligibleTeamBase):
    """An eligible team that cannot break, as it withdrew from the tournament."""

    type: Literal["withdrew"]


@final
class BreaksEarlier(EligibleTeamBase):
    """An eligible team that breaks in an earlier category instead."""

    type: Literal["breaks_earlier"]
    break_category_id: int = Field(
        description="The ID of the earliest such category that the team breaks in.",
        examples=[42],
    )


type EligibleTeam = Annotated[
    Contender
    | Excluded
    | TooManySubstitutes
    | TooManyIronPersonRounds
    | IronPersonWithoutPermission
    | Withdrew
    | BreaksEarlier,
    Field(discriminator="type"),
]


def eligible_team_from_schema(eligible: db_schemas.EligibleTeam) -> EligibleTeam:
    standing = TeamStanding.from_domain(eligible.standing)
    match eligible.prospect:
        case breaks.Contender():
            return Contender(type="contender", standing=standing)
        case breaks.Excluded():
            return Excluded(type="excluded", standing=standing)
        case wsdc.TooManySubstitutes():
            return TooManySubstitutes(type="too_many_substitutes", standing=standing)
        case australs.TooManyIronPersonRounds():
            return TooManyIronPersonRounds(
                type="too_many_iron_person_rounds",
                standing=standing,
            )
        case australs.IronPersonWithoutPermission():
            return IronPersonWithoutPermission(
                type="iron_person_without_permission",
                standing=standing,
            )
        case breaks.Withdrew():
            return Withdrew(type="withdrew", standing=standing)
        case breaks.BreaksEarlier():
            return BreaksEarlier(
                type="breaks_earlier",
                standing=standing,
                break_category_id=eligible.prospect.category_id,
            )
        case _:  # pragma: no cover
            assert_never(eligible.prospect)


class BreakBase(BaseModel):
    team_ids: list[int] = Field(
        description="The IDs of the teams that break, from the first seed.",
        examples=[[3, 1, 4, 2]],
    )
    passed_over_team_ids: list[int] = Field(
        description=(
            "The IDs of the teams that the institution cap keeps out, from the best, "
            "although a team that comes after them breaks."
        ),
        examples=[[6]],
    )
    ties: list[list[int]] = Field(
        description=(
            "Each group of level teams whose order decides who breaks or with which "
            "seed, as team IDs in the order that the tab director chose."
        ),
        examples=[[[4, 2, 5]]],
    )


@final
class ProposedBreak(BreakBase):
    """Who breaks by the standings, the tournament's rules, and the order given."""

    type: Literal["proposed_break"]


@final
class UndecidedTies(BaseModel):
    """Groups of level teams that the tab director has to put in an order.

    Who breaks, or with which seed, depends on it. Giving an order can make the order
    of another group matter.
    """

    type: Literal["undecided_ties"]
    ties: list[list[int]] = Field(
        description="The IDs of the teams in each group.",
        examples=[[[2, 4, 5]]],
    )


type BreakProposal = Annotated[
    ProposedBreak | UndecidedTies,
    Field(discriminator="type"),
]


def break_proposal_from_domain(proposal: breaks.BreakProposal) -> BreakProposal:
    match proposal:
        case breaks.Break():
            return ProposedBreak(
                type="proposed_break",
                team_ids=[*proposal.team_ids],
                passed_over_team_ids=[*proposal.passed_over_ids],
                ties=[[*tie] for tie in proposal.ties],
            )
        case breaks.UndecidedTies():
            return UndecidedTies(
                type="undecided_ties",
                ties=[[*tie] for tie in proposal.ties],
            )
        case _:  # pragma: no cover
            assert_never(proposal)


@final
class BreakChoice(BaseModel):
    """The break that the tab director wants, as it was proposed."""

    model_config = ConfigDict(extra="forbid")

    team_ids: list[StrictPositiveInt64] = Field(examples=[[3, 1, 4, 2]])
    ties: list[list[StrictPositiveInt64]] = Field(examples=[[[4, 2, 5]]])


@final
class Break(BreakBase):
    follows_standings: bool = Field(
        description=(
            "Whether the break still follows the standings and the tournament's rules. "
            "It does not if teams have become level since, as nobody has chosen "
            "between them. Once a round of the category is drawn, the break stands "
            "anyway."
        ),
        examples=[True],
    )

    @classmethod
    def from_schema(cls, made: db_schemas.MadeBreak) -> Self:
        return cls(
            team_ids=[*made.record.team_ids],
            passed_over_team_ids=[*made.record.passed_over_ids],
            ties=[[*tie] for tie in made.record.ties],
            follows_standings=made.follows_standings,
        )


@final
class NotReadyCategory(BaseModel):
    break_category_id: int = Field(examples=[42])
    reason: elimination.NotReadyToDraw = Field(
        examples=[elimination.NotReadyToDraw.BREAK_NOT_MADE],
    )


@final
class JudgeBreak(BaseModel):
    model_config = ConfigDict(extra="forbid")

    judge_ids: list[StrictPositiveInt64] = Field(
        description=(
            "The IDs of the judges in the judge break. Once there are any, only "
            "they can judge an elimination round."
        ),
        examples=[[1, 2, 3]],
    )
