from tabbit.database import models
from tabbit.database.schemas.room import Room
from tabbit.debating.british_parliamentary import DebatePosition
from tabbit.debating.british_parliamentary import UndecidedDebate


def test_debate_model_keeps_its_pull_ups() -> None:
    """A debate's model keeps which teams were pulled up, for later draws to count."""
    drawn = UndecidedDebate(
        team_ids=frozendict(zip(DebatePosition, [1, 2, 3, 4], strict=True)),
        pulled_up=frozenset({4}),
    )

    saved = models.Debate.from_domain(
        models.Round(id=2, tournament_id=1),
        drawn,
        Room(id=3, tournament_id=1, name="Simon 3.40"),
    )

    assert saved.to_domain() == drawn
