"""Template rendering configuration for views."""

from pathlib import Path
from typing import Final

from fastapi.templating import Jinja2Templates

templates: Final = Jinja2Templates(directory=Path(__file__).parent / "templates")
