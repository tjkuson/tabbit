from pathlib import Path
from typing import Final
from typing import final

import platformdirs
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict
from sqlalchemy import URL


@final
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="tabbit_")

    data_dir: Path = platformdirs.user_data_path("tabbit")

    @property
    def database_url(self) -> URL:
        path = self.data_dir / "tabbit.db"
        return URL.create("sqlite+aiosqlite", database=str(path))


settings: Final = Settings()
