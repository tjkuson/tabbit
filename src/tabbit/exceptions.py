class TabbitError(Exception):
    pass


class TabbitLoggerError(TabbitError):
    pass


class TabbitSlugTakenError(TabbitError):
    pass


class TabbitSpeakersNotFoundError(TabbitError):
    def __init__(self, speaker_ids: set[int]) -> None:
        super().__init__(f"Speakers {sorted(speaker_ids)} were not found.")
        self.speaker_ids = speaker_ids
