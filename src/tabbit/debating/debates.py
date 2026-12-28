"""The debates and results of every format."""

from typing import NewType
from typing import assert_never

from tabbit.debating import british_parliamentary
from tabbit.debating import wsdc
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions as TeamPositionsOf

DebateId = NewType("DebateId", int)

type AnyPosition = british_parliamentary.Position | wsdc.Side | BracketPlace

type TeamPositions = (
    TeamPositionsOf[british_parliamentary.Position]
    | TeamPositionsOf[wsdc.Side]
    | TeamPositionsOf[BracketPlace]
)

type PreliminaryDebate = (
    british_parliamentary.PreliminaryDebate | wsdc.PreliminaryDebate
)

type EliminationDebate = (
    british_parliamentary.EliminationDebate
    | wsdc.EliminationDebateBeforeToss
    | wsdc.EliminationDebate
)

type Debate = PreliminaryDebate | EliminationDebate

type Result = british_parliamentary.Result | wsdc.Result


def decide(debate: Debate, result: Result) -> Debate:
    """Decide a debate by a result, which replaces any that it already has.

    Raises what the `decide` of the debate's format does.
    """
    match debate:
        case (
            british_parliamentary.PreliminaryDebate()
            | british_parliamentary.EliminationDebate()
        ):
            return british_parliamentary.decide(debate, result)
        case (
            wsdc.PreliminaryDebate()
            | wsdc.EliminationDebateBeforeToss()
            | wsdc.EliminationDebate()
        ):
            return wsdc.decide(debate, result)
        case _:  # pragma: no cover
            assert_never(debate)
