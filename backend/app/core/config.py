from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SAUDA_", extra="ignore")

    app_name: str = "Sauda"
    environment: str = "development"
    api_prefix: str = "/api/v1"
    # In development the SMS provider is not connected: every code is accepted if it equals this value.
    dev_sms_code: str = "1234"
    default_language: str = "ru"
    # SQLite file for quick local runs; PostgreSQL in docker-compose:
    # SAUDA_DATABASE_URL=postgresql+psycopg://sauda:sauda_dev@localhost:5433/sauda
    database_url: str = "sqlite:///./sauda.db"
    seed_demo_data: bool = True

    # Listing photos. "local" keeps files in media_dir and serves them at /media; "s3" uses the settings below
    # (SeaweedFS from docker-compose: endpoint http://localhost:8333, any keys).
    media_backend: str = "local"
    media_dir: str = "./media"
    max_photo_mb: int = 10
    max_photos: int = 10
    s3_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = "sauda-media"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_public_url: str = ""


settings = Settings()
