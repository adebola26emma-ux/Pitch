from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./pitch.db"
    secret_key: str = "development-only-change-me"
    storage_dir: Path = Path("./storage")
    frontend_origin: str = "http://localhost:8000"
    session_days: int = 14
    max_upload_mb: int = 50
    cookie_secure: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()