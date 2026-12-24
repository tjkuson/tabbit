from dataclasses import dataclass
from typing import final

from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TournamentCreate:
    name: str
    abbreviation: str | None
    slug: str
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule


@final
@dataclass(frozen=True, slots=True)
class Tournament:
    id: int
    name: str
    abbreviation: str | None
    slug: str
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule


@final
@dataclass(frozen=True, slots=True)
class TournamentPatch:
    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    slug: str | Unset = Unset
    same_institution_rule: SameInstitutionRule | Unset = Unset
    panel_institution_rule: PanelInstitutionRule | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListTournamentsQuery:
    offset: int
    limit: int
    name: str | None = None
