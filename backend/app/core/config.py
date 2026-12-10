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


settings = Settings()
