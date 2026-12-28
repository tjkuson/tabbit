import enum
from typing import Annotated
from typing import Self
from typing import assert_never
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field
from pydantic import StringConstraints

from tabbit.database.schemas import tournament as db_schemas
from tabbit.debating import formats
from tabbit.debating import rounds
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.http.api.schemas.feedback import FeedbackExpectations
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.regulations import Regulations
from tabbit.http.api.schemas.regulations import RegulationsCreate
from tabbit.http.api.schemas.regulations import RegulationsPatch
from tabbit.http.api.schemas.regulations import change_regulations
from tabbit.http.api.schemas.regulations import new_regulations
from tabbit.http.api.schemas.regulations import regulations_from_domain

type Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+$")]


@final
class TournamentCreate(BaseModel):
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
    regulations: RegulationsCreate = Field(
        description=(
            "The tournament's format, which it cannot change later, and how it differs "
            "from the usual rules. Whatever is left out is as the rules say."
        ),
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
    feedback_expectations: FeedbackExpectations | MISSING = Field(
        default=MISSING,
        description="If this is left out, it is what is usual for the format.",
    )

    def to_schema(self) -> db_schemas.TournamentCreate:
        format_ = formats.Format(self.regulations.format)
        return db_schemas.TournamentCreate(
            name=self.name,
            abbreviation=self.abbreviation,
            slug=self.slug,
            same_institution_rule=self.same_institution_rule,
            panel_institution_rule=self.panel_institution_rule,
            feedback_expectations=(
                format_.rules.usual_feedback
                if self.feedback_expectations is MISSING
                else self.feedback_expectations.to_domain()
            ),
            regulations=new_regulations(self.regulations),
        )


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
class Tournament(BaseModel):
    id: int = Field(examples=[42])
    name: str = Field(examples=["World Universities Debating Championships 2025"])
    abbreviation: str | None = Field(examples=["WUDC 2025"])
    slug: str = Field(examples=["eudc2025", "oxfordiv2025"])
    regulations: Regulations = Field(
        description="The tournament's format, and what it can choose within its rules.",
    )
    draw_schedule: DrawSchedule = Field(
        description=(
            "Whether the preliminary rounds are drawn in advance, all in one draw, or "
            "round by round. In a WSDC tournament, that can go by the number of teams, "
            "so it can change until the first draw is made."
        ),
        examples=[DrawSchedule.ROUND_BY_ROUND],
    )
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

    @classmethod
    def from_schema(
        cls,
        tournament: db_schemas.Tournament,
        schedule: rounds.DrawSchedule,
    ) -> Self:
        return cls(
            id=tournament.id,
            name=tournament.name,
            abbreviation=tournament.abbreviation,
            slug=tournament.slug,
            regulations=regulations_from_domain(tournament.regulations),
            draw_schedule=draw_schedule_from_domain(schedule),
            same_institution_rule=tournament.same_institution_rule,
            panel_institution_rule=tournament.panel_institution_rule,
            feedback_expectations=FeedbackExpectations.from_domain(
                tournament.feedback_expectations,
            ),
        )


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
    regulations: RegulationsPatch | MISSING = Field(
        default=MISSING,
        description=(
            "What to change in the tournament's regulations. Whatever is left out stays "
            "as it is."
        ),
    )
    same_institution_rule: SameInstitutionRule | MISSING = Field(
        default=MISSING,
        examples=[SameInstitutionRule.AVOID],
    )
    panel_institution_rule: PanelInstitutionRule | MISSING = Field(
        default=MISSING,
        examples=[PanelInstitutionRule.IGNORE],
    )
    feedback_expectations: FeedbackExpectations | MISSING = MISSING

    def to_schema(
        self,
        regulations: formats.Regulations,
    ) -> db_schemas.TournamentPatch:
        """Build the patch for a tournament that has these regulations.

        Raises:
            TabbitOtherFormatError: If the patch has those of another format.
        """
        changes = self.model_dump(exclude={"regulations", "feedback_expectations"})
        if self.regulations is not MISSING:
            changes["regulations"] = change_regulations(regulations, self.regulations)
        if self.feedback_expectations is not MISSING:
            changes["feedback_expectations"] = self.feedback_expectations.to_domain()
        return db_schemas.TournamentPatch(**changes)


@final
class ListTournamentsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Slug | None = None
