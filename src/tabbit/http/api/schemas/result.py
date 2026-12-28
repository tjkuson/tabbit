"""The results of every format."""

from typing import Annotated
from typing import assert_never

from pydantic import Field

from tabbit.debating import british_parliamentary
from tabbit.debating import debates
from tabbit.debating import wsdc
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentaryEliminationResult,
)
from tabbit.http.api.schemas.british_parliamentary import (
    BritishParliamentaryPreliminaryResult,
)
from tabbit.http.api.schemas.wsdc import WsdcPanelDecision
from tabbit.http.api.schemas.wsdc import WsdcWalkover

type Result = Annotated[
    BritishParliamentaryPreliminaryResult
    | BritishParliamentaryEliminationResult
    | WsdcPanelDecision
    | WsdcWalkover,
    Field(discriminator="type"),
]


def result_from_domain(result: debates.Result, revision: int) -> Result:
    match result:
        case british_parliamentary.PreliminaryResult():
            return BritishParliamentaryPreliminaryResult.from_domain(result, revision)
        case british_parliamentary.EliminationResult():
            return BritishParliamentaryEliminationResult.from_domain(result, revision)
        case wsdc.PanelDecision():
            return WsdcPanelDecision.from_domain(result, revision)
        case wsdc.Walkover():
            return WsdcWalkover.from_domain(result, revision)
        case _:  # pragma: no cover
            assert_never(result)
