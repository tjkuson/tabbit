import enum
from typing import Annotated
from typing import Literal
from typing import assert_never
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.database.schemas import tournament as db_schemas
from tabbit.debating import british_parliamentary
from tabbit.debating import rounds
from tabbit.debating import wsdc
from tabbit.debating.formats import Format
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.wsdc import BallotCount
from tabbit.debating.wsdc import DrawMethod
from tabbit.http.api.schemas.feedback import FeedbackExpectations
from tabbit.http.api.schemas.fields import NonBlankStr

type Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+$")]


class TournamentCreateBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr = Field(
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: NonBlankStr | None = Field(default=None, examples=["WUDC 2025"])
    slug: Slug = Field(
        description=(
            "The tournament's name in web addresses, of the letters a to z and the "
            "digits 0 to 9. No two tournaments have the same one."
        ),
        examples=["eudc2025", "oxfordiv2025"],
    )
    same_institution_rule: SameInstitutionRule = Field(
        default=SameInstitutionRule.NEVER,
        description=(
            "Whether a judge should not judge a speaker from their own institution "
            "at all, should judge them only if nobody better is free, or it does not "
            "matter."
        ),
        examples=[SameInstitutionRule.NEVER],
    )
    panel_institution_rule: PanelInstitutionRule = Field(
        default=PanelInstitutionRule.AVOID,
        description=(
            "Whether two judges who share an institution should not be on a debate "
            "together at all, should be only if nobody better is free, or it does "
            "not matter. They share an institution if each of them is from it, or "
            "has a conflict with it."
        ),
        examples=[PanelInstitutionRule.AVOID],
    )


@final
class BritishParliamentaryTournamentCreate(TournamentCreateBase):
    format: Literal["british_parliamentary"]
    feedback_expectations: FeedbackExpectations = FeedbackExpectations.from_domain(
        Format.BRITISH_PARLIAMENTARY.rules.usual_feedback,
    )

    def to_regulations(self) -> british_parliamentary.Regulations:
        return british_parliamentary.Regulations()


@final
class WsdcTournamentCreate(TournamentCreateBase):
    format: Literal["wsdc"]
    feedback_expectations: FeedbackExpectations = FeedbackExpectations.from_domain(
        Format.WSDC.rules.usual_feedback,
    )
    draw_method: DrawMethod = Field(
        default=wsdc.Regulations.usual().draw_method,
        description="How the tournament draws its preliminary rounds.",
        examples=[DrawMethod.IN_ADVANCE],
    )
    ballot_count: BallotCount = Field(
        default=wsdc.Regulations.usual().ballot_count,
        description="How the tournament counts the ballots that teams have won.",
        examples=[BallotCount.OUT_OF_THREE],
    )

    def to_regulations(self) -> wsdc.Regulations:
        return wsdc.Regulations(
            draw_method=self.draw_method,
            ballot_count=self.ballot_count,
        )


type TournamentCreate = Annotated[
    BritishParliamentaryTournamentCreate | WsdcTournamentCreate,
    Field(
        title="TournamentCreate",
        discriminator="format",
        description="A tournament cannot change its format later.",
    ),
]


def tournament_create_to_schema(
    tournament: TournamentCreate,
) -> db_schemas.TournamentCreate:
    return db_schemas.TournamentCreate(
        name=tournament.name,
        abbreviation=tournament.abbreviation,
        slug=tournament.slug,
        same_institution_rule=tournament.same_institution_rule,
        panel_institution_rule=tournament.panel_institution_rule,
        feedback_expectations=tournament.feedback_expectations.to_domain(),
        regulations=tournament.to_regulations(),
    )


class TournamentBase(BaseModel):
    id: int = Field(examples=[42])
    name: str = Field(examples=["World Universities Debating Championships 2025"])
    abbreviation: str | None = Field(examples=["WUDC 2025"])
    slug: str = Field(examples=["eudc2025", "oxfordiv2025"])
    same_institution_rule: SameInstitutionRule = Field(
        description=(
            "Whether a judge should not judge a speaker from their own institution "
            "at all, should judge them only if nobody better is free, or it does not "
            "matter."
        ),
        examples=[SameInstitutionRule.NEVER],
    )
    panel_institution_rule: PanelInstitutionRule = Field(
        description=(
            "Whether two judges who share an institution should not be on a debate "
            "together at all, should be only if nobody better is free, or it does "
            "not matter. They share an institution if each of them is from it, or "
            "has a conflict with it."
        ),
        examples=[PanelInstitutionRule.AVOID],
    )
    feedback_expectations: FeedbackExpectations


@final
class BritishParliamentaryTournament(TournamentBase):
    format: Literal[Format.BRITISH_PARLIAMENTARY]


@final
class DrawSchedule(enum.Enum):
    IN_ADVANCE = "in_advance"
    ROUND_BY_ROUND = "round_by_round"


def draw_schedule_from_domain(schedule: rounds.DrawSchedule) -> DrawSchedule:
    match schedule:
        case rounds.DrawnInAdvance():
            return DrawSchedule.IN_ADVANCE
        case rounds.DrawnRoundByRound():
            return DrawSchedule.ROUND_BY_ROUND
        case _:  # pragma: no cover
            assert_never(schedule)


@final
class WsdcTournament(TournamentBase):
    format: Literal[Format.WSDC]
    draw_method: DrawMethod = Field(
        description=(
            "How the preliminary rounds are drawn. By the rules, a tournament that "
            "starts with fewer than 24 competing teams draws all of them in advance, "
            "and a larger one draws them round by round."
        ),
        examples=[DrawMethod.BY_TEAM_COUNT],
    )
    draw_schedule: DrawSchedule = Field(
        description=(
            "Whether `draw_method` has the preliminary rounds drawn in advance, all in "
            "one draw, or round by round. If that goes by the number of teams, this "
            "can change until the first draw is made."
        ),
        examples=[DrawSchedule.IN_ADVANCE],
    )
    ballot_count: BallotCount = Field(
        description=(
            "How the ballots that teams have won are counted, to separate teams on the "
            "same number of wins. By the rules, every ballot counts. If debates have "
            "panels of different sizes, each debate can count out of three instead."
        ),
        examples=[BallotCount.EVERY_BALLOT],
    )


type Tournament = Annotated[
    BritishParliamentaryTournament | WsdcTournament,
    Field(discriminator="format"),
]


def tournament_from_schema(
    tournament: db_schemas.Tournament,
    schedule: rounds.DrawSchedule,
) -> Tournament:
    feedback_expectations = FeedbackExpectations.from_domain(
        tournament.feedback_expectations,
    )
    match tournament.regulations:
        case british_parliamentary.Regulations():
            return BritishParliamentaryTournament(
                format=Format.BRITISH_PARLIAMENTARY,
                id=tournament.id,
                name=tournament.name,
                abbreviation=tournament.abbreviation,
                slug=tournament.slug,
                same_institution_rule=tournament.same_institution_rule,
                panel_institution_rule=tournament.panel_institution_rule,
                feedback_expectations=feedback_expectations,
            )
        case wsdc.Regulations(draw_method=draw_method, ballot_count=ballot_count):
            return WsdcTournament(
                format=Format.WSDC,
                id=tournament.id,
                name=tournament.name,
                abbreviation=tournament.abbreviation,
                slug=tournament.slug,
                same_institution_rule=tournament.same_institution_rule,
                panel_institution_rule=tournament.panel_institution_rule,
                feedback_expectations=feedback_expectations,
                draw_method=draw_method,
                draw_schedule=draw_schedule_from_domain(schedule),
                ballot_count=ballot_count,
            )
        case _:  # pragma: no cover
            assert_never(tournament.regulations)


@final
class TournamentPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(
        default=MISSING,
        examples=["World Universities Debating Championships 2025"],
    )
    abbreviation: NonBlankStr | MISSING | None = Field(
        default=MISSING,
        examples=["WUDC 2025"],
    )
    slug: Slug | MISSING = Field(default=MISSING, examples=["eudc2025", "oxfordiv2025"])
    same_institution_rule: SameInstitutionRule | MISSING = Field(
        default=MISSING,
        examples=[SameInstitutionRule.AVOID],
    )
    panel_institution_rule: PanelInstitutionRule | MISSING = Field(
        default=MISSING,
        examples=[PanelInstitutionRule.IGNORE],
    )
    feedback_expectations: FeedbackExpectations | MISSING = MISSING
    draw_method: DrawMethod | MISSING = Field(
        default=MISSING,
        description="How a WSDC tournament draws its preliminary rounds.",
        examples=[DrawMethod.IN_ADVANCE],
    )
    ballot_count: BallotCount | MISSING = Field(
        default=MISSING,
        description="How a WSDC tournament counts the ballots that teams have won.",
        examples=[BallotCount.OUT_OF_THREE],
    )

    def to_schema(self) -> db_schemas.TournamentPatch:
        changes = self.model_dump(exclude={"feedback_expectations"})
        if self.feedback_expectations is not MISSING:
            changes["feedback_expectations"] = self.feedback_expectations.to_domain()
        return db_schemas.TournamentPatch(**changes)


@final
class ListTournamentsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Slug | None = None
