from typing import final

from tabbit.debating.positions import OpposedSide


@final
class Side(OpposedSide):
    AFFIRMATIVE = "affirmative"
    NEGATIVE = "negative"
