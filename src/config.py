from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Production-grade configuration settings for the entire application."""
    
    DATABASE_URL: str = "postgresql://postgres:pass@localhost:5432/postgres"
    DB_POOL_MIN_SIZE: int = 5
    DB_POOL_MAX_SIZE: int = 20

    REDIS_URL: str = "redis://localhost:6379"
    
    FAILURE_THRESHOLD: float = 0.2
    MAX_RETRIES: int = 3
    JOB_TIMEOUT_SECONDS: int = 600
    
    API_URL: str = "http://127.0.0.1:8000/api/v1/scrape"
    
    TARGET_PACKAGE: str = "com.instagram.android"
    
    MIN_SCROLL_SPEED_MS: int = 300
    MAX_SCROLL_SPEED_MS: int = 800
    MIN_SCROLL_DISTANCE_RATIO: float = 0.3
    MAX_SCROLL_DISTANCE_RATIO: float = 0.5
    
    MIN_WAIT_TIME_SECONDS: float = 1.0
    MAX_WAIT_TIME_SECONDS: float = 3.0
    ELEMENT_TIMEOUT_SECONDS: int = 10
    UI_POLL_INTERVAL_SECONDS: float = 0.5
    
    MAX_INTERACTIONS: int = 10
    MAX_RECOVERY_ATTEMPTS: int = 3
    
    FORCE_STOP_TIMEOUT_SECONDS: int = 5
    APP_LAUNCH_WAIT_SECONDS: float = 4.0
    
    POPUP_INDICATORS: list[str] = ["rate", "update", "allow", "deny", "cancel", "ok", "dismiss", "no thanks", "later"]
    FEED_INDICATORS: list[str] = ["like", "comment", "share", "home", "feed", "explore"]
    UPLOAD_INDICATORS: list[str] = ["upload", "post", "share", "caption", "next", "done", "gallery", "select"]
    
    HUMAN_SCROLL_VARIATION: float = 0.2
    HUMAN_TAP_DELAY_MIN_MS: int = 100
    HUMAN_TAP_DELAY_MAX_MS: int = 300

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True
    )


settings = Settings()