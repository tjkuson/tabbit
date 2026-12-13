from pathlib import Path
from typing import Final
from typing import final

import platformdirs
from pydantic import Field
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict
from sqlalchemy import URL


@final
class Settings(BaseSettings):
    """Application settings, read from `TABBIT_`-prefixed environment variables.

    Attributes:
        data_dir: Directory for files that Tabbit stores.
        database_url: Database connection URL in SQLAlchemy format.
            Defaults to an SQLite database in the data directory.
    """

    model_config = SettingsConfigDict(env_prefix="tabbit_")

    data_dir: Path = platformdirs.user_data_path("tabbit", appauthor=False)
    database_url: str = Field(
        default_factory=lambda data: URL.create(
            "sqlite+aiosqlite",
            database=str(data["data_dir"] / "tabbit.db"),
        ).render_as_string()
    )


settings: Final = Settings()
