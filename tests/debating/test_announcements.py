from collections.abc import Mapping

import pytest

from tabbit.debating.announcements import AnnouncedDebate
from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import ChangedDebate
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import DeletedTeam
from tabbit.debating.announcements import Draw
from tabbit.debating.announcements import DrawnDebate
from tabbit.debating.announcements import MovedJudge
from tabbit.debating.announcements import SeatInRoom
from tabbit.debating.formats import AnyPosition
from tabbit.debating.formats.wsdc import Side
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced
from tabbit.debating.positions import BracketPlace
from tabbit.debating.positions import TeamPositions
from tabbit.debating.rounds import DebateId


def _debate(
    room_name: str,
    *team_ids: int,
    judge_roles: Mapping[int, JudgeRole] = frozendict(),
) -> DrawnDebate:
    """Give a debate between a proposition and an opposition."""
    return DrawnDebate(
        room_name=room_name,
        positions=TeamPositions.in_order(Side, team_ids),
        judge_roles={JudgeId(judge_id): role for judge_id, role in judge_roles.items()},
    )


def _draw(
    *,
    to_be_held: Mapping[int, DrawnDebate] = frozendict(),
    held: Mapping[int, DrawnDebate] = frozendict(),
    forfeited: Mapping[int, DrawnDebate] = frozendict(),
) -> Draw:
    return Draw(
        to_be_held={DebateId(key): debate for key, debate in to_be_held.items()},
        held={DebateId(key): debate for key, debate in held.items()},
        forfeited={DebateId(key): debate for key, debate in forfeited.items()},
    )


def _seat(debate_id: int, role: JudgeRole, room_name: str) -> SeatInRoom:
    return SeatInRoom(Seat(debate_id=DebateId(debate_id), role=role), room_name)


def test_debate_in_another_room_is_listed_as_it_was_and_as_it_is() -> None:
    """Two debates that swap rooms are listed in order of ID. One that stays is not."""
    first = _debate("Room 3.204", 1, 2)
    second = _debate("Room 4.209", 3, 4)
    first_now = _debate("Room 4.209", 1, 2)
    second_now = _debate("Room 3.204", 3, 4)
    third = _debate("Room 5.201", 5, 6)
    announced = Announcement.of(
        {DebateId(1): first, DebateId(2): second, DebateId(3): third},
    )

    now = _draw(to_be_held={3: third, 2: second_now, 1: first_now})
    changes = announced.changes_to(now)

    assert [*changes.changed_debates] == [1, 2]
    assert changes == Changes(
        changed_debates={
            DebateId(1): ChangedDebate(first.to_announced(), first_now),
            DebateId(2): ChangedDebate(second.to_announced(), second_now),
        },
    )


def test_judge_in_another_place_is_listed_with_both_places() -> None:
    """A judge can leave, join, or change role or debate. One who stays is left out."""
    chair = JudgeRole.CHAIR
    panellist = JudgeRole.PANELLIST
    announced = Announcement.of(
        {
            DebateId(1): _debate(
                "Room 3.204", 1, 2, judge_roles={1: chair, 2: panellist}
            ),
            DebateId(2): _debate(
                "Room 4.209", 3, 4, judge_roles={3: chair, 4: panellist}
            ),
        },
    )

    now = _draw(
        to_be_held={
            1: _debate("Room 3.204", 1, 2, judge_roles={1: chair, 4: panellist}),
            2: _debate("Room 4.209", 3, 4, judge_roles={5: chair, 3: panellist}),
        },
    )
    changes = announced.changes_to(now)

    assert changes == Changes(
        moved_judges={
            JudgeId(2): MovedJudge(_seat(1, panellist, "Room 3.204"), Unplaced()),
            JudgeId(3): MovedJudge(
                _seat(2, chair, "Room 4.209"),
                _seat(2, panellist, "Room 4.209"),
            ),
            JudgeId(4): MovedJudge(
                _seat(2, panellist, "Room 4.209"),
                _seat(1, panellist, "Room 3.204"),
            ),
            JudgeId(5): MovedJudge(Unplaced(), _seat(2, chair, "Room 4.209")),
        },
    )


def test_held_debate_needs_nothing_announced() -> None:
    """Its room, its teams, and who judged it concern nobody now."""
    announced = Announcement.of(
        {DebateId(1): _debate("Room 3.204", 1, 2, judge_roles={1: JudgeRole.CHAIR})},
    )

    now = _draw(
        held={1: _debate("Room 4.209", 2, 1, judge_roles={2: JudgeRole.PANELLIST})},
    )

    assert announced.changes_to(now) == Changes()


def test_judge_is_listed_if_one_of_their_debates_is_still_to_be_held() -> None:
    """A judge who joins or leaves a debate still to be held is a change to announce."""
    panellist = JudgeRole.PANELLIST
    announced = Announcement.of(
        {
            DebateId(1): _debate("Room 3.204", 1, 2, judge_roles={1: panellist}),
            DebateId(2): _debate("Room 4.209", 3, 4, judge_roles={2: panellist}),
        },
    )

    now = _draw(
        held={1: _debate("Room 3.204", 1, 2, judge_roles={2: panellist})},
        to_be_held={2: _debate("Room 4.209", 3, 4, judge_roles={1: panellist})},
    )

    held = _seat(1, panellist, "Room 3.204")
    to_be_held = _seat(2, panellist, "Room 4.209")
    assert announced.changes_to(now).moved_judges == {
        JudgeId(1): MovedJudge(announced_place=held, place=to_be_held),
        JudgeId(2): MovedJudge(announced_place=to_be_held, place=held),
    }


def test_forfeited_debate_has_to_be_announced() -> None:
    """Teams 1 and 2 were told to go, and team 3 has their place in it now."""
    chair = {1: JudgeRole.CHAIR}
    announced = _debate("Room 3.204", 1, 2, judge_roles=chair)
    now = _debate("Room 3.204", 3, 2, judge_roles=chair)

    changes = Announcement.of({DebateId(1): announced}).changes_to(
        _draw(forfeited={1: now}),
    )

    assert changes == Changes(
        called_off_debates={
            DebateId(1): ChangedDebate(announced.to_announced(), now),
        },
        moved_judges={
            JudgeId(1): MovedJudge(
                _seat(1, JudgeRole.CHAIR, "Room 3.204"),
                Unplaced(),
            ),
        },
    )


def test_debate_that_is_on_again_has_to_be_announced() -> None:
    """The team was put back after the draw was announced without its debate."""
    debate = _debate("Room 3.204", 1, 2, judge_roles={1: JudgeRole.CHAIR})

    changes = Announcement({}).changes_to(_draw(to_be_held={1: debate}))

    assert changes == Changes(
        unannounced_debates={DebateId(1): debate},
        moved_judges={
            JudgeId(1): MovedJudge(
                Unplaced(),
                _seat(1, JudgeRole.CHAIR, "Room 3.204"),
            ),
        },
    )


@pytest.mark.parametrize(
    ("announced", "now", "has_other_teams"),
    [
        pytest.param(
            {BracketPlace.HIGHER_PLACE: 1, BracketPlace.LOWER_PLACE: 2},
            TeamPositions.in_order(Side, [2, 1]),
            False,
            id="toss since",
        ),
        pytest.param(
            {BracketPlace.HIGHER_PLACE: 1, BracketPlace.LOWER_PLACE: 2},
            TeamPositions.in_order(BracketPlace, [2, 1]),
            True,
            id="seeds the other way round",
        ),
        pytest.param(
            {BracketPlace.HIGHER_PLACE: DeletedTeam, BracketPlace.LOWER_PLACE: 2},
            TeamPositions.in_order(Side, [2, 1]),
            True,
            id="higher seed deleted before the toss",
        ),
        pytest.param(
            {Side.PROPOSITION: 1, Side.OPPOSITION: 2},
            TeamPositions.in_order(Side, [2, 1]),
            True,
            id="sides swapped",
        ),
    ],
)
def test_only_a_toss_can_change_positions_unannounced(
    announced: Mapping[AnyPosition, int | DeletedTeam],
    now: TeamPositions[Side] | TeamPositions[BracketPlace],
    *,
    has_other_teams: bool,
) -> None:
    """The teams hear their sides at the toss."""
    changed = ChangedDebate(
        AnnouncedDebate(room_name="Room 3.204", team_ids=announced, judge_roles={}),
        DrawnDebate(room_name="Room 3.204", positions=now, judge_roles={}),
    )

    assert changed.has_other_teams is has_other_teams
