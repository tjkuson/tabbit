"""How each team did in a debate, in every format."""

from typing import Annotated
from typing import assert_never

from pydantic import Field

from tabbit.debating import formats
from tabbit.debating import rulings
from tabbit.debating.formats import australs
from tabbit.debating.formats import british_parliamentary
from tabbit.debating.formats import wsdc
from tabbit.debating.results import Undecided
from tabbit.http.api.schemas.australs import AustralsTeamResult
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentaryEliminationTeamResult,
)
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentaryPreliminaryTeamResult,
)
from tabbit.http.api.schemas.ruling import RuledTeamResult
from tabbit.http.api.schemas.wsdc import WsdcJudgedTeamResult
from tabbit.http.api.schemas.wsdc import WsdcUnopposedTeamResult
from tabbit.http.api.schemas.wsdc import WsdcWalkoverTeamResult

type TeamResult = Annotated[
    BritishParliamentaryPreliminaryTeamResult
    | BritishParliamentaryEliminationTeamResult
    | WsdcJudgedTeamResult
    | WsdcWalkoverTeamResult
    | WsdcUnopposedTeamResult
    | AustralsTeamResult
    | RuledTeamResult,
    Field(discriminator="type"),
]


def team_results_from_domain(debate: formats.Debate) -> list[TeamResult]:
    match debate:
        case british_parliamentary.PreliminaryDebate():
            return [
                BritishParliamentaryPreliminaryTeamResult.from_domain(team_id, result)
                for team_id, result in debate.team_results().items()
            ]
        case british_parliamentary.EliminationDebate():
            if debate.outcome is Undecided:
                return []
            elif isinstance(debate.outcome, rulings.Ruling):
                ruled = debate.outcome.team_results(debate.positions)
                return [
                    RuledTeamResult.from_domain(team_id, result)
                    for team_id, result in ruled.items()
                ]
            advancing = debate.advancing_team_ids()
            return [
                BritishParliamentaryEliminationTeamResult(
                    type="british_parliamentary_elimination",
                    team_id=team_id,
                    is_advancing=team_id in advancing,
                )
                for team_id in debate.positions.team_ids.values()
            ]
        case (
            wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            return [
                _from_wsdc(team_id, result)
                for team_id, result in debate.team_results().items()
            ]
        case (
            australs.PreliminaryDebate()
            | australs.EliminationDebateBeforeToss()
            | australs.EliminationDebate()
        ):
            return [
                _from_australs(team_id, result)
                for team_id, result in debate.team_results().items()
            ]
        case _:  # pragma: no cover
            assert_never(debate)


def _from_wsdc(
    team_id: int,
    result: wsdc.TeamResult,
) -> (
    WsdcJudgedTeamResult
    | WsdcWalkoverTeamResult
    | WsdcUnopposedTeamResult
    | RuledTeamResult
):
    match result:
        case wsdc.JudgedTeamResult():
            return WsdcJudgedTeamResult.from_domain(team_id, result)
        case wsdc.WalkoverTeamResult():
            return WsdcWalkoverTeamResult.from_domain(team_id, result)
        case wsdc.UnopposedTeamResult():
            return WsdcUnopposedTeamResult(type="wsdc_unopposed", team_id=team_id)
        case rulings.RuledTeamResult():
            return RuledTeamResult.from_domain(team_id, result)
        case _:  # pragma: no cover
            assert_never(result)


def _from_australs(
    team_id: int,
    result: australs.TeamResult,
) -> AustralsTeamResult | RuledTeamResult:
    match result:
        case australs.JudgedTeamResult():
            return AustralsTeamResult.from_domain(team_id, result)
        case rulings.RuledTeamResult():
            return RuledTeamResult.from_domain(team_id, result)
        case _:  # pragma: no cover
            assert_never(result)
