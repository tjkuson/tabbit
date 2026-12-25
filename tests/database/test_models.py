from tabbit.database import models
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import Seating
from tabbit.debating.british_parliamentary import UndecidedPreliminaryDebate


def test_debate_model_keeps_its_pull_ups() -> None:
    """A debate's model keeps which teams were pulled up, for later draws to count."""
    drawn = UndecidedPreliminaryDebate(
        seating=Seating(frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True))),
        pulled_up=frozenset({4}),
    )

    saved = models.Debate.from_domain(
        models.Round(id=2, tournament_id=1),
        drawn,
        room_id=3,
    )

    assert saved.to_domain() == drawn
