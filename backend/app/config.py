from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kshetra:kshetra@localhost:5432/kshetra"

    # Photos, voice notes and exports. "local" writes to media_dir; "s3" to a private bucket.
    storage: str = "local"
    media_dir: Path = Path("./data/media")
    s3_bucket: str = ""
    s3_endpoint: str = ""

    # Every outside service can be switched off. Reports still reach a reviewer without them.
    weather_enabled: bool = True
    satellite_enabled: bool = True
    gemini_enabled: bool = False
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_timeout_s: float = 12

    # Folder with model.onnx and model.json made by ml/export.py. Empty means no image model.
    model_dir: str = ""

    # Give a submitted case to the reviewer with the fewest open cases.
    auto_assign: bool = True

    consent_version: str = "2026-12-27"
    session_days: int = 90
    staff_session_hours: int = 12
    frontend_dist: str = ""


settings = Settings()
