from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    HOST: str = "0.0.0.0"
    PORT: int = 8000

    API_KEY: str = ""

    DOWNLOAD_DIR: str = "downloads"
    FILE_TTL_MINUTES: int = 60
    CLEANUP_INTERVAL_SECONDS: int = 300
    COOKIEFILE: str = ""
    REQUEST_TIMEOUT: int = 30
    MAX_VIDEO_SIZE_MB: int = 0

    HTTP_PROXY: str = ""
    HTTPS_PROXY: str = ""

    @property
    def proxy_url(self) -> str | None:
        return self.HTTPS_PROXY or self.HTTP_PROXY or None

    @property
    def download_path(self) -> Path:
        p = Path(self.DOWNLOAD_DIR)
        if not p.is_absolute():
            p = Path(__file__).resolve().parent.parent / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cookie_path(self) -> Path | None:
        if not self.COOKIEFILE:
            return None
        p = Path(self.COOKIEFILE)
        if not p.is_absolute():
            p = Path(__file__).resolve().parent.parent / p
        return p if p.exists() else None


@lru_cache()
def get_settings() -> Settings:
    return Settings()
