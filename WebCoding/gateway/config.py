from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = Field(min_length=1)
    anthropic_base_url: str = "https://api.anthropic.com"
    admin_token: str = Field(min_length=1)
    # Эти пользователи портала получают доступ к админке (по входу email+пароль).
    # Первый администратор создаётся отсюда; дальше админов добавляют в панели /ui.
    admin_emails: list[str] = ["pavel.shtemenko@gmail.com"]
    database_url: str = "sqlite+aiosqlite:///./gateway.db"
    redis_url: str | None = None

    max_tokens_cap: int = 8192  # потолок max_tokens на запрос
    max_body_bytes: int = 32 * 1024 * 1024
    window_hours: int = 6  # длина скользящего окна для window_token_limit
    default_rpm: int = 60  # лимит запросов в минуту по умолчанию
    upstream_timeout: float = 600.0
    max_retries: int = 3
    max_upstream_connections: int = 1000
    usage_flush_interval: float = 1.0
    log_level: str = "INFO"
    portal_test_model: str = ""
    portal_models: list[str] = []

    seller_name: str = ""
    seller_inn: str = ""
    seller_city: str = ""
    seller_phone: str = ""
    seller_email: str = ""
    privacy_details: str = ""
    legal_approved: bool = False
    rk_mode: str = "off"
    rk_login: str = ""
    rk_test_password1: str = Field(default="", repr=False)
    rk_test_password2: str = Field(default="", repr=False)
    rk_live_password1: str = Field(default="", repr=False)
    rk_live_password2: str = Field(default="", repr=False)
    rk_send_receipt: bool = False
    rk_live_approved: bool = False
