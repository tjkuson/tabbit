"""Tournament database schemas."""

from dataclasses import dataclass
from typing import final

from tabbit.debating.judges import PanelInstitutionRule
from tabbit.debating.judges import SameInstitutionRule
from tabbit.sentinel import Unset


@final
@dataclass(frozen=True, slots=True)
class TournamentCreate:
    """Schema for creating a tournament."""

    name: str
    abbreviation: str | None
    slug: str
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule


@final
@dataclass(frozen=True, slots=True)
class Tournament:
    """Schema for a tournament with ID."""

    id: int
    name: str
    abbreviation: str | None
    slug: str
    same_institution_rule: SameInstitutionRule
    panel_institution_rule: PanelInstitutionRule


@final
@dataclass(frozen=True, slots=True)
class TournamentPatch:
    """Schema for partially updating a tournament."""

    name: str | Unset = Unset
    abbreviation: str | Unset | None = Unset
    slug: str | Unset = Unset
    same_institution_rule: SameInstitutionRule | Unset = Unset
    panel_institution_rule: PanelInstitutionRule | Unset = Unset


@final
@dataclass(frozen=True, slots=True)
class ListTournamentsQuery:
    """Schema for listing tournaments with filters."""

    offset: int
    limit: int
    name: str | None = None
