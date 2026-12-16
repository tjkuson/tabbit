"""Template rendering configuration for views."""

from pathlib import Path
from typing import Final

from fastapi.templating import Jinja2Templates
from jinja2 import StrictUndefined

templates: Final = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.undefined = StrictUndefined
