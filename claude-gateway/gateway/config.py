from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str
    anthropic_base_url: str = "https://api.anthropic.com"
    admin_token: str
    database_url: str = "sqlite+aiosqlite:///./gateway.db"
    redis_url: str | None = None

    max_tokens_cap: int = 8192          # потолок max_tokens на запрос
    max_body_bytes: int = 32 * 1024 * 1024
    window_hours: int = 6               # длина скользящего окна для window_token_limit
    default_rpm: int = 60               # лимит запросов в минуту по умолчанию
    upstream_timeout: float = 600.0
    max_retries: int = 3
    max_upstream_connections: int = 1000
    usage_flush_interval: float = 1.0
    log_level: str = "INFO"
