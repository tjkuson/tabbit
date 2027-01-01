from typing import Annotated
from typing import Literal
from typing import Self
from typing import assert_never
from typing import final

from pydantic import MISSING
from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from tabbit.database.schemas import break_category as db_schemas
from tabbit.debating import breaks
from tabbit.debating.breaks import MultipleBreaks
from tabbit.debating.breaks import Speakers
from tabbit.http.api.schemas.fields import NonBlankStr
from tabbit.http.api.schemas.fields import StrictBreakSize
from tabbit.http.api.schemas.fields import StrictPositiveInt64


@final
class EveryTeam(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["every_team"]

    def to_domain(self) -> breaks.EveryTeam:
        return breaks.EveryTeam()


@final
class TagRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["tag_rule"]
    speakers: Speakers = Field(examples=[Speakers.EVERY])
    tag_ids: list[StrictPositiveInt64] = Field(min_length=1, examples=[[1, 2]])

    @classmethod
    def from_domain(cls, tag_rule: breaks.TagRule) -> Self:
        return cls(
            type="tag_rule",
            speakers=tag_rule.speakers,
            tag_ids=sorted(tag_rule.tag_ids),
        )

    def to_domain(self) -> breaks.TagRule:
        return breaks.TagRule(speakers=self.speakers, tag_ids=frozenset(self.tag_ids))


type Eligibility = Annotated[EveryTeam | TagRule, Field(discriminator="type")]


def eligibility_from_domain(eligibility: breaks.Eligibility) -> Eligibility:
    match eligibility:
        case breaks.EveryTeam():
            return EveryTeam(type="every_team")
        case breaks.TagRule():
            return TagRule.from_domain(eligibility)
        case _:  # pragma: no cover
            assert_never(eligibility)


class BreakCategoryBase(BaseModel):
    name: NonBlankStr = Field(examples=["Open", "English as a Second Language"])
    tournament_id: StrictPositiveInt64 = Field(examples=[42])
    sequence: StrictPositiveInt64 = Field(
        description=(
            "The category's number in the order in which the breaks are made, from 1."
        ),
        examples=[1],
    )
    multiple_breaks: MultipleBreaks = Field(
        description=(
            "Whether a team that breaks in an earlier category can break in this "
            "one too. If it cannot, the next best team breaks in its place."
        ),
        examples=[MultipleBreaks.FORBIDDEN],
    )
    eligibility: Eligibility


@final
class BreakCategoryCreate(BreakCategoryBase):
    model_config = ConfigDict(extra="forbid")

    size: StrictBreakSize = Field(
        description=(
            "The number of teams that break. In British Parliamentary tournaments, it "
            "is 4 or 6 times a power of 2, and with 6 times, the best third of the "
            "teams miss the first elimination round. In the other formats, it is any "
            "number from 2, and the best teams miss the first elimination round "
            "unless it is a power of 2."
        ),
        examples=[16, 24, 48],
    )
    round_ids: list[StrictPositiveInt64] = Field(
        default=[],
        description=(
            "The IDs of the elimination rounds in which the category's teams debate. "
            "The category can be drawn when there is one for each round of its "
            "break, and they are held in order of sequence."
        ),
        examples=[[6, 7, 8]],
    )
    excluded_team_ids: list[StrictPositiveInt64] = Field(
        default=[],
        description="The IDs of the teams that cannot break in the category.",
        examples=[[9]],
    )

    def to_schema(self) -> db_schemas.BreakCategoryCreate:
        return db_schemas.BreakCategoryCreate(
            tournament_id=self.tournament_id,
            name=self.name,
            sequence=self.sequence,
            size=self.size,
            multiple_breaks=self.multiple_breaks,
            eligibility=self.eligibility.to_domain(),
            round_ids=frozenset(self.round_ids),
            excluded_team_ids=frozenset(self.excluded_team_ids),
        )


@final
class BreakCategory(BreakCategoryBase):
    id: int = Field(examples=[42])
    size: int = Field(
        description="The number of teams that break.",
        examples=[16, 24, 48],
    )
    round_ids: list[int] = Field(
        description=(
            "The IDs of the elimination rounds in which the category's teams debate. "
            "The category can be drawn when there is one for each round of its "
            "break, and they are held in order of sequence."
        ),
        examples=[[6, 7, 8]],
    )
    excluded_team_ids: list[int] = Field(
        description="The IDs of the teams that cannot break in the category.",
        examples=[[9]],
    )

    @classmethod
    def from_schema(cls, category: db_schemas.BreakCategory) -> Self:
        return cls(
            id=category.id,
            tournament_id=category.tournament_id,
            name=category.name,
            sequence=category.sequence,
            size=category.bracket.team_count,
            multiple_breaks=category.multiple_breaks,
            eligibility=eligibility_from_domain(category.eligibility),
            round_ids=[*category.round_ids],
            excluded_team_ids=sorted(category.excluded_team_ids),
        )


@final
class BreakCategoryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlankStr | MISSING = Field(default=MISSING, examples=["Open"])
    sequence: StrictPositiveInt64 | MISSING = Field(default=MISSING, examples=[1])
    size: StrictBreakSize | MISSING = Field(default=MISSING, examples=[16])
    multiple_breaks: MultipleBreaks | MISSING = Field(
        default=MISSING,
        examples=[MultipleBreaks.ALLOWED],
    )
    eligibility: Eligibility | MISSING = MISSING
    round_ids: list[StrictPositiveInt64] | MISSING = Field(
        default=MISSING,
        description=(
            "Once the category has debates, its drawn rounds stay first and it keeps "
            "its number of rounds."
        ),
        examples=[[6, 7, 8]],
    )
    excluded_team_ids: list[StrictPositiveInt64] | MISSING = Field(
        default=MISSING,
        description="A break that has been made keeps a team that is excluded later.",
        examples=[[9]],
    )

    def to_schema(self) -> db_schemas.BreakCategoryPatch:
        changes = self.model_dump(
            exclude={"eligibility", "round_ids", "excluded_team_ids"},
        )
        if self.eligibility is not MISSING:
            changes["eligibility"] = self.eligibility.to_domain()
        if self.round_ids is not MISSING:
            changes["round_ids"] = frozenset(self.round_ids)
        if self.excluded_team_ids is not MISSING:
            changes["excluded_team_ids"] = frozenset(self.excluded_team_ids)
        return db_schemas.BreakCategoryPatch(**changes)
