class TabbitError(Exception):
    pass


class TabbitLoggerError(TabbitError):
    pass


class TabbitDatabaseVersionError(TabbitError):
    pass


class TabbitSlugTakenError(TabbitError):
    pass


class TabbitTeamNameTakenError(TabbitError):
    pass


class TabbitRoundSequenceTakenError(TabbitError):
    pass


class TabbitRoundDrawnError(TabbitError):
    pass


class TabbitRoundHasBallotsError(TabbitError):
    pass


class TabbitTeamCountError(TabbitError):
    def __init__(self, team_count: int) -> None:
        super().__init__(f"Debates cannot be filled with {team_count} teams.")
        self.team_count = team_count


class TabbitSpeakersNotFoundError(TabbitError):
    def __init__(self, speaker_ids: set[int]) -> None:
        super().__init__(f"Speakers {sorted(speaker_ids)} were not found.")
        self.speaker_ids = speaker_ids


class TabbitDebateError(TabbitError):
    pass


class TabbitBallotError(TabbitError, ValueError):
    pass


class TabbitBallotChangedError(TabbitError):
    pass


class TabbitRoundUnfinishedError(TabbitError):
    pass


class TabbitLaterRoundDrawnError(TabbitError):
    pass
