from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://postgres:pass@localhost:5432/assessment_db"

    DB_POOL_MIN_SIZE: int = 5
    DB_POOL_MAX_SIZE: int = 20

    REDIS_URL: str = "redis://localhost:6379"
    FAILURE_THRESHOLD: float = 0.2
    MAX_RETRIES: int = 3
    JOB_TIMEOUT_SECONDS: int = 600

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )


settings = Settings()
