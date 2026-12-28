from dataclasses import dataclass
from typing import final


@final
@dataclass(frozen=True, slots=True)
class Regulations:
    """The rules leave a British Parliamentary tournament nothing to choose."""
