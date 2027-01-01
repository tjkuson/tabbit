"""How a tournament of each format can differ from the usual rules."""

from dataclasses import replace
from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import Strict
from pydantic import model_validator

from tabbit.debating import breaks
from tabbit.debating import formats
from tabbit.debating import marks
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.formats.australs import PullUp
from tabbit.debating.formats.australs import TeamRanking
from tabbit.debating.formats.wsdc import BallotCount
from tabbit.debating.formats.wsdc import DrawMethod
from tabbit.debating.marks import MarkStep
from tabbit.debating.regulations import TabbitOtherFormatError
from tabbit.http.api.schemas.australs import AustralsMarkLimit
from tabbit.http.api.schemas.fields import StrictNonNegativeInt64
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class MarkRange(BaseModel):
    """The marks that a judge can give a speech."""

    model_config = ConfigDict(extra="forbid")

    lowest: Annotated[AustralsMarkLimit, Strict()] = Field(examples=[70])
    highest: Annotated[AustralsMarkLimit, Strict()] = Field(examples=[80])
    step: MarkStep = Field(examples=[MarkStep.WHOLE_MARKS])

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    @classmethod
    def from_domain(cls, range_: marks.MarkRange) -> Self:
        return cls(lowest=range_.lowest, highest=range_.highest, step=range_.step)

    def to_domain(self) -> marks.MarkRange:
        return marks.MarkRange(self.lowest, self.highest, self.step)


@final
class BestTeams(BaseModel):
    """The best teams break, wherever they are from."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["best_teams"]


@final
class InstitutionCap(BaseModel):
    """Only so many teams from an institution break.

    A team that would not have broken without the cap takes the place of one over it if
    it has enough wins, and nobody from its institution breaks. If there are too few of
    those, the best of the teams over the cap break after all.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["institution_cap"]
    most_teams: StrictPositiveInt64 = Field(
        description=(
            "How many teams from an institution can break. In a break of more than 16, "
            "another can for every 8 teams above that."
        ),
        examples=[3],
    )
    wins_to_replace: StrictNonNegativeInt64 = Field(
        description="How many wins a team needs to take the place of one over the cap.",
        examples=[5],
    )


type BreakRule = Annotated[
    BestTeams | InstitutionCap,
    Field(discriminator="type"),
]


def _break_rule_from_domain(rule: breaks.BreakRule) -> BreakRule:
    match rule:
        case breaks.BestTeams():
            return BestTeams(type="best_teams")
        case breaks.InstitutionCap():
            return InstitutionCap(
                type="institution_cap",
                most_teams=rule.most_teams,
                wins_to_replace=rule.wins_to_replace,
            )
        case _:  # pragma: no cover
            assert_never(rule)


def _break_rule_to_domain(rule: BreakRule) -> breaks.BreakRule:
    match rule:
        case BestTeams():
            return breaks.BestTeams()
        case InstitutionCap():
            return breaks.InstitutionCap(
                most_teams=rule.most_teams,
                wins_to_replace=rule.wins_to_replace,
            )
        case _:  # pragma: no cover
            assert_never(rule)


type MostIronPersonRounds = Annotated[
    StrictNonNegativeInt64,
    Field(
        description=(
            "The most preliminary rounds in which one speaker can give two of a team's "
            "main speeches. Above that, the team cannot break."
        ),
        examples=[3],
    ),
]

type MostMissedRounds = Annotated[
    StrictNonNegativeInt64,
    Field(
        description=(
            "The most preliminary rounds that a speaker can miss. Above that, they are "
            "not ranked."
        ),
        examples=[3],
    ),
]


@final
class BritishParliamentaryRegulations(BaseModel):
    """The rules leave a British Parliamentary tournament nothing to choose."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["british_parliamentary"]


@final
class WsdcRegulations(BaseModel):
    format: Literal["wsdc"]
    draw_method: DrawMethod = Field(examples=[DrawMethod.BY_TEAM_COUNT])
    ballot_count: BallotCount = Field(examples=[BallotCount.EVERY_BALLOT])


@final
class AustralsRegulations(BaseModel):
    format: Literal["australs"]
    substantive_marks: MarkRange
    reply_marks: MarkRange
    team_ranking: TeamRanking = Field(examples=[TeamRanking.WINS])
    pull_up: PullUp = Field(examples=[PullUp.BEST_TEAM])
    break_rule: BreakRule
    most_iron_person_rounds: MostIronPersonRounds
    most_missed_rounds: MostMissedRounds


type Regulations = Annotated[
    BritishParliamentaryRegulations | WsdcRegulations | AustralsRegulations,
    Field(discriminator="format"),
]


def regulations_from_domain(regulations: formats.Regulations) -> Regulations:
    match regulations:
        case british_parliamentary.Regulations():
            return BritishParliamentaryRegulations(format="british_parliamentary")
        case wsdc.Regulations():
            return WsdcRegulations(
                format="wsdc",
                draw_method=regulations.draw_method,
                ballot_count=regulations.ballot_count,
            )
        case australs.Regulations():
            return AustralsRegulations(
                format="australs",
                substantive_marks=MarkRange.from_domain(
                    regulations.marking.substantive,
                ),
                reply_marks=MarkRange.from_domain(regulations.marking.reply),
                team_ranking=regulations.team_ranking,
                pull_up=regulations.pull_up,
                break_rule=_break_rule_from_domain(regulations.break_rule),
                most_iron_person_rounds=regulations.most_iron_person_rounds,
                most_missed_rounds=regulations.most_missed_rounds,
            )
        case _:  # pragma: no cover
            assert_never(regulations)


@final
class WsdcRegulationsCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["wsdc"]
    draw_method: DrawMethod = Field(
        default=wsdc.Regulations().draw_method,
        description=(
            "How the preliminary rounds are drawn. By the rules, a tournament that "
            "starts with fewer than 24 competing teams draws all of them in advance, "
            "and a larger one draws them round by round."
        ),
        examples=[DrawMethod.IN_ADVANCE],
    )
    ballot_count: BallotCount = Field(
        default=wsdc.Regulations().ballot_count,
        description=(
            "How the ballots that teams have won are counted. By the rules, every "
            "ballot counts. If debates have panels of different sizes, each debate can "
            "count out of three instead."
        ),
        examples=[BallotCount.OUT_OF_THREE],
    )

    def to_domain(self) -> wsdc.Regulations:
        return wsdc.Regulations(
            draw_method=self.draw_method,
            ballot_count=self.ballot_count,
        )


@final
class AustralsRegulationsCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["australs"]
    substantive_marks: MarkRange = Field(
        default=MarkRange.from_domain(australs.Regulations().marking.substantive),
        description="What a judge can give a main speech.",
    )
    reply_marks: MarkRange = Field(
        default=MarkRange.from_domain(australs.Regulations().marking.reply),
        description="What a judge can give a reply.",
    )
    team_ranking: TeamRanking = Field(
        default=australs.Regulations().team_ranking,
        description=(
            "What ranks teams before their speaker points do, and decides the brackets "
            "of the draw. The win ratio is the share of its debates that a team has "
            "won, so it does not count a missed round against the team."
        ),
        examples=[TeamRanking.WIN_RATIO],
    )
    pull_up: PullUp = Field(
        default=australs.Regulations().pull_up,
        examples=[PullUp.LEAST_PULLED_UP],
    )
    break_rule: BreakRule = Field(
        default=_break_rule_from_domain(australs.Regulations().break_rule),
        description="Which of the teams that can break do.",
    )
    most_iron_person_rounds: MostIronPersonRounds = (
        australs.Regulations().most_iron_person_rounds
    )
    most_missed_rounds: MostMissedRounds = australs.Regulations().most_missed_rounds

    @model_validator(mode="after")
    def check_debating_rules(self) -> Self:
        self.to_domain()
        return self

    def to_domain(self) -> australs.Regulations:
        return australs.Regulations(
            marking=australs.MarkingScale(
                substantive=self.substantive_marks.to_domain(),
                reply=self.reply_marks.to_domain(),
            ),
            team_ranking=self.team_ranking,
            pull_up=self.pull_up,
            break_rule=_break_rule_to_domain(self.break_rule),
            most_iron_person_rounds=self.most_iron_person_rounds,
            most_missed_rounds=self.most_missed_rounds,
        )


type RegulationsCreate = Annotated[
    BritishParliamentaryRegulations | WsdcRegulationsCreate | AustralsRegulationsCreate,
    Field(discriminator="format"),
]


def new_regulations(regulations: RegulationsCreate) -> formats.Regulations:
    match regulations:
        case BritishParliamentaryRegulations():
            return british_parliamentary.Regulations()
        case WsdcRegulationsCreate() | AustralsRegulationsCreate():
            return regulations.to_domain()
        case _:  # pragma: no cover
            assert_never(regulations)


@final
class WsdcRegulationsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["wsdc"]
    draw_method: DrawMethod | MISSING = Field(
        default=MISSING,
        examples=[DrawMethod.IN_ADVANCE],
    )
    ballot_count: BallotCount | MISSING = Field(
        default=MISSING,
        examples=[BallotCount.OUT_OF_THREE],
    )

    def apply_to(self, regulations: wsdc.Regulations) -> wsdc.Regulations:
        return replace(regulations, **self.model_dump(exclude={"format"}))


@final
class AustralsRegulationsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["australs"]
    substantive_marks: MarkRange | MISSING = MISSING
    reply_marks: MarkRange | MISSING = MISSING
    team_ranking: TeamRanking | MISSING = Field(
        default=MISSING,
        examples=[TeamRanking.WIN_RATIO],
    )
    pull_up: PullUp | MISSING = Field(
        default=MISSING,
        examples=[PullUp.LEAST_PULLED_UP],
    )
    break_rule: BreakRule | MISSING = MISSING
    most_iron_person_rounds: MostIronPersonRounds | MISSING = MISSING
    most_missed_rounds: MostMissedRounds | MISSING = MISSING

    def apply_to(self, regulations: australs.Regulations) -> australs.Regulations:
        new_marks = {}
        if self.substantive_marks is not MISSING:
            new_marks["substantive"] = self.substantive_marks.to_domain()
        if self.reply_marks is not MISSING:
            new_marks["reply"] = self.reply_marks.to_domain()
        marking = replace(regulations.marking, **new_marks)
        changes = self.model_dump(
            include={
                "team_ranking",
                "pull_up",
                "most_iron_person_rounds",
                "most_missed_rounds",
            },
        )
        if self.break_rule is not MISSING:
            changes["break_rule"] = _break_rule_to_domain(self.break_rule)
        return replace(regulations, marking=marking, **changes)


type RegulationsPatch = Annotated[
    BritishParliamentaryRegulations | WsdcRegulationsPatch | AustralsRegulationsPatch,
    Field(discriminator="format"),
]


def change_regulations(
    regulations: formats.Regulations,
    change: RegulationsPatch,
) -> formats.Regulations:
    """Build the regulations that a tournament would have after a change.

    Raises:
        TabbitOtherFormatError: If the change is for another format.
        TabbitTotalsCannotDifferError: If judges would have to give every team the same
            marks.
    """
    match change:
        case BritishParliamentaryRegulations():
            if isinstance(regulations, british_parliamentary.Regulations):
                return regulations
        case WsdcRegulationsPatch():
            if isinstance(regulations, wsdc.Regulations):
                return change.apply_to(regulations)
        case AustralsRegulationsPatch():
            if isinstance(regulations, australs.Regulations):
                return change.apply_to(regulations)
        case _:  # pragma: no cover
            assert_never(change)
    raise TabbitOtherFormatError
