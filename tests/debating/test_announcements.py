from tabbit.debating.announcements import Announcement
from tabbit.debating.announcements import Changes
from tabbit.debating.announcements import MovedDebate
from tabbit.debating.announcements import MovedJudge
from tabbit.debating.judges import JudgeId
from tabbit.debating.judges import JudgeRole
from tabbit.debating.panels import DebateId
from tabbit.debating.panels import Seat
from tabbit.debating.panels import Unplaced


def test_debate_in_another_room_is_listed_with_both_rooms() -> None:
    """Two debates that swap rooms are listed in order of ID. One that stays is not."""
    announced = Announcement(
        room_names={
            DebateId(1): "Room 3.204",
            DebateId(2): "Room 4.209",
            DebateId(3): "Room 5.201",
        },
        seats={},
    )
    now = Announcement(
        room_names={
            DebateId(2): "Room 3.204",
            DebateId(1): "Room 4.209",
            DebateId(3): "Room 5.201",
        },
        seats={},
    )

    changes = announced.changes_to(now, held=[])

    assert changes == Changes(
        moved_debates=[
            MovedDebate(
                debate_id=DebateId(1),
                announced_room_name="Room 3.204",
                room_name="Room 4.209",
            ),
            MovedDebate(
                debate_id=DebateId(2),
                announced_room_name="Room 4.209",
                room_name="Room 3.204",
            ),
        ],
        moved_judges=[],
    )


def test_judge_in_another_place_is_listed_with_both_places() -> None:
    """A judge can leave, join, or change role or debate. One who stays is left out."""
    room_names = {DebateId(1): "Room 3.204", DebateId(2): "Room 4.209"}
    first_chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    first_panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    second_chair = Seat(debate_id=DebateId(2), role=JudgeRole.CHAIR)
    second_panellist = Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST)
    announced = Announcement(
        room_names=room_names,
        seats={
            JudgeId(1): first_chair,
            JudgeId(2): first_panellist,
            JudgeId(3): second_chair,
            JudgeId(4): second_panellist,
        },
    )
    now = Announcement(
        room_names=room_names,
        seats={
            JudgeId(1): first_chair,
            JudgeId(3): second_panellist,
            JudgeId(4): first_panellist,
            JudgeId(5): second_chair,
        },
    )

    changes = announced.changes_to(now, held=[])

    assert changes == Changes(
        moved_debates=[],
        moved_judges=[
            MovedJudge(
                judge_id=JudgeId(2),
                announced_place=first_panellist,
                place=Unplaced(),
            ),
            MovedJudge(
                judge_id=JudgeId(3),
                announced_place=second_chair,
                place=second_panellist,
            ),
            MovedJudge(
                judge_id=JudgeId(4),
                announced_place=second_panellist,
                place=first_panellist,
            ),
            MovedJudge(
                judge_id=JudgeId(5),
                announced_place=Unplaced(),
                place=second_chair,
            ),
        ],
    )


def test_held_debate_needs_nothing_announced() -> None:
    """Its room, and a judge taken off or put on it afterwards, concern nobody now."""
    chair = Seat(debate_id=DebateId(1), role=JudgeRole.CHAIR)
    panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    announced = Announcement(
        room_names={DebateId(1): "Room 3.204"},
        seats={JudgeId(1): chair},
    )
    now = Announcement(
        room_names={DebateId(1): "Room 4.209"},
        seats={JudgeId(2): panellist},
    )

    changes = announced.changes_to(now, held=[DebateId(1)])

    assert changes == Changes(moved_debates=[], moved_judges=[])


def test_judge_is_listed_if_one_of_their_debates_is_still_to_be_held() -> None:
    """A judge who joins or leaves a debate still to be held is a change to announce."""
    room_names = {DebateId(1): "Room 3.204", DebateId(2): "Room 4.209"}
    held_panellist = Seat(debate_id=DebateId(1), role=JudgeRole.PANELLIST)
    panellist = Seat(debate_id=DebateId(2), role=JudgeRole.PANELLIST)
    announced = Announcement(
        room_names=room_names,
        seats={JudgeId(1): held_panellist, JudgeId(2): panellist},
    )
    now = Announcement(
        room_names=room_names,
        seats={JudgeId(1): panellist, JudgeId(2): held_panellist},
    )

    changes = announced.changes_to(now, held=[DebateId(1)])

    assert changes.moved_judges == [
        MovedJudge(
            judge_id=JudgeId(1),
            announced_place=held_panellist,
            place=panellist,
        ),
        MovedJudge(
            judge_id=JudgeId(2),
            announced_place=panellist,
            place=held_panellist,
        ),
    ]
