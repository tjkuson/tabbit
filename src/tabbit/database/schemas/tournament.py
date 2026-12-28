from dataclasses import dataclass
from typing import final

from tabbit.debating.feedback import FeedbackExpectations
from tabbit.debating.formats import Format
from tabbit.debating.formats import Regulations
from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.debating.wsdc import BallotCount
from tabbit.debating.wsdc import DrawMethod
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TournamentCreate:
    name: str
    abbreviation: str | None
    slug: str
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule
    feedback_expectations: FeedbackExpectations
    regulations: Regulations


@final
@dataclass(frozen=True, slots=True)
class Tournament:
    id: int
    name: str
    abbreviation: str | None
    slug: str
    format: Format
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule
    feedback_expectations: FeedbackExpectations
    regulations: Regulations


@final
@dataclass(frozen=True, slots=True)
class TournamentPatch:
    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    slug: str | Unset = Unset
    same_institution_rule: SameInstitutionRule | Unset = Unset
    panel_institution_rule: PanelInstitutionRule | Unset = Unset
    feedback_expectations: FeedbackExpectations | Unset = Unset
    draw_method: DrawMethod | Unset = Unset
    ballot_count: BallotCount | Unset = Unset
