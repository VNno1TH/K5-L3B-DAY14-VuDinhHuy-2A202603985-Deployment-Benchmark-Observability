"""
Config — 12-Factor: mọi cấu hình đọc từ biến môi trường.
"""
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv(override=False)


def _get_float_env(*names: str, default: float) -> float:
    for name in names:
        val = os.getenv(name)
        if val is not None and val != "":
            try:
                return float(val)
            except ValueError:
                continue
    return default


def _get_int_env(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is not None and val != "":
        try:
            return int(val)
        except ValueError:
            return default
    return default


@dataclass
class Settings:
    port: int = field(default_factory=lambda: _get_int_env("PORT", 8000))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", ""))
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    rate_limit_per_minute: int = field(
        default_factory=lambda: _get_int_env("RATE_LIMIT_PER_MINUTE", 10)
    )
    daily_budget_usd: float = field(
        default_factory=lambda: _get_float_env("DAILY_BUDGET_USD", "MONTHLY_BUDGET_USD", default=1.0)
    )


settings = Settings()
