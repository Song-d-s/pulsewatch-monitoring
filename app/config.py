from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PULSEWATCH_", env_file=".env", env_ignore_empty=True, extra="ignore")
    database_url: str = "sqlite:///./pulsewatch.db"
    api_key: str | None = None
    encryption_key: str | None = None
    alert_latency_ms: float = Field(default=1000, gt=0)
    confirmations: int = Field(default=2, ge=1, le=10)
    retention_days: int = Field(default=100, ge=1)
    concurrency: int = Field(default=8, ge=1, le=64)
    brand: str = "PulseWatch"
    public_ids: list[int] = []
    ai_url: str | None = None
    ai_model: str = "local"
    ai_token: str | None = None
    rate_limit: int = Field(default=120, ge=1)


settings = Settings()
