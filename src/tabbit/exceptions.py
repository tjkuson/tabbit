from collections.abc import Sequence


class TabbitError(Exception):
    pass


class TabbitLoggerError(TabbitError):
    pass


class TabbitDatabaseVersionError(TabbitError):
    pass


class TabbitSlugTakenError(TabbitError):
    pass


class TabbitInstitutionNameTakenError(TabbitError):
    pass


class TabbitConflictKindNameTakenError(TabbitError):
    pass


class TabbitTeamNameTakenError(TabbitError):
    pass


class TabbitTagNameTakenError(TabbitError):
    pass


class TabbitTeamNotFoundError(TabbitError):
    pass


class TabbitRoomNameTakenError(TabbitError):
    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(f"More than one room would be called: {', '.join(names)}.")
        self.names = names


class TabbitRoomOrderError(TabbitError):
    pass


class TabbitRoomUnavailableError(TabbitError):
    pass


class TabbitRoomTakenError(TabbitError):
    pass


class TabbitRoomShortageError(TabbitError):
    def __init__(self, missing_rooms: int) -> None:
        super().__init__(f"{missing_rooms} debates would be without a room.")
        self.missing_rooms = missing_rooms


class TabbitRoundSequenceTakenError(TabbitError):
    pass


class TabbitRoundDrawnError(TabbitError):
    pass


class TabbitRoundHasBallotsError(TabbitError):
    pass


class TabbitRoundHasJudgesError(TabbitError):
    pass


class TabbitOtherDrawError(TabbitError):
    pass


class TabbitTeamCountError(TabbitError):
    def __init__(self, team_count: int, teams_per_debate: int) -> None:
        super().__init__(
            f"Debates of {teams_per_debate} cannot be filled with {team_count} teams.",
        )
        self.team_count = team_count
        self.teams_per_debate = teams_per_debate


class TabbitSpeakersNotFoundError(TabbitError):
    def __init__(self, speaker_ids: set[int]) -> None:
        super().__init__(f"Speakers {sorted(speaker_ids)} were not found.")
        self.speaker_ids = speaker_ids


class TabbitJudgesNotFoundError(TabbitError):
    def __init__(self, judge_ids: set[int]) -> None:
        super().__init__(f"Judges {sorted(judge_ids)} were not found.")
        self.judge_ids = judge_ids


class TabbitJudgeOnDebateError(TabbitError):
    pass


class TabbitDebateError(TabbitError):
    pass


class TabbitDebateHeldError(TabbitError):
    pass


class TabbitBallotError(TabbitError, ValueError):
    pass


class TabbitBallotChangedError(TabbitError):
    pass


class TabbitRoundUnfinishedError(TabbitError):
    pass


class TabbitRoundFinishedError(TabbitError):
    pass


class TabbitLaterRoundDrawnError(TabbitError):
    pass
