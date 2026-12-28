def is_small_tournament(team_count: int) -> bool:
    """Say whether the rules draw every preliminary round before the tournament.

    The rules go by how many teams there are when it starts (rules 6.1 to 6.4). A swing
    team is not one of them (procedure 4.3).
    """
    return team_count < 24
