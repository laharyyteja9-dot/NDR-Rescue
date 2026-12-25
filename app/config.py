"""All settings come from environment variables. See .env.example."""
import os
from dataclasses import dataclass, field


def _b(name, default="false"):
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _db_url():
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./ndr.db")
    # Hosted Postgres providers hand out postgres:// URLs with libpq-only options.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
    if url.startswith("postgresql+asyncpg") and "?" in url:
        base, query = url.split("?", 1)
        ssl = any(p in query for p in ("sslmode=require", "sslmode=verify", "ssl=require"))
        url = base + ("?ssl=require" if ssl else "")
    return url


@dataclass
class Settings:
    database_url: str = field(default_factory=_db_url)
    app_secret: str = field(default_factory=lambda: os.getenv("APP_SECRET", ""))
    public_url: str = field(default_factory=lambda: os.getenv("PUBLIC_URL", "").rstrip("/"))
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    eval_hooks: bool = field(default_factory=lambda: _b("EVAL_HOOKS_ENABLED"))
    # TMS
    tms_base: str = field(default_factory=lambda: os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/"))
    tms_rpm: int = field(default_factory=lambda: int(os.getenv("TMS_MAX_RPM", "27")))
    tms_live_reserve: int = field(default_factory=lambda: int(os.getenv("TMS_LIVE_RESERVE", "10")))
    tms_timeout: float = field(default_factory=lambda: float(os.getenv("TMS_TIMEOUT_S", "8")))
    write_deadline: float = field(default_factory=lambda: float(os.getenv("WRITE_DEADLINE_S", "60")))
    pilot_key: str = field(default_factory=lambda: os.getenv("PILOT_TMS_KEY", ""))
    sync_interval: float = field(default_factory=lambda: float(os.getenv("SYNC_INTERVAL_S", "300")))
    outreach_per_tick: int = field(default_factory=lambda: int(os.getenv("OUTREACH_PER_TICK", "20")))
    webhook_secret: str = field(default_factory=lambda: os.getenv("WEBHOOK_SECRET", ""))
    # Conversation
    reminder_delay: float = field(default_factory=lambda: float(os.getenv("REMINDER_DELAY_S", "7200")))
    escalate_delay: float = field(default_factory=lambda: float(os.getenv("ESCALATE_DELAY_S", "7200")))
    worker_interval: float = field(default_factory=lambda: float(os.getenv("WORKER_INTERVAL_S", "5")))
    worker_enabled: bool = field(default_factory=lambda: _b("WORKER_ENABLED", "true"))
    # Console
    ops_user: str = field(default_factory=lambda: os.getenv("OPS_USER", "ops"))
    ops_password: str = field(default_factory=lambda: os.getenv("OPS_PASSWORD", ""))
    judge_password: str = field(default_factory=lambda: os.getenv("JUDGE_PASSWORD", ""))   # public test login "judge"
    # LLM: none | anthropic | openai (any OpenAI-compatible endpoint)
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "none").lower())
    llm_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", ""))
    llm_fallbacks: str = field(default_factory=lambda: os.getenv("LLM_FALLBACK_MODELS", ""))
    llm_base: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "").rstrip("/"))
    llm_timeout: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "6")))
    llm_in_inr: float = field(default_factory=lambda: float(os.getenv("LLM_INR_PER_M_INPUT", "0")))
    llm_out_inr: float = field(default_factory=lambda: float(os.getenv("LLM_INR_PER_M_OUTPUT", "0")))
    # Voice (Twilio). Calls ONLY ever go to VOICE_TEST_NUMBER.
    voice_enabled: bool = field(default_factory=lambda: _b("VOICE_ENABLED"))
    twilio_sid: str = field(default_factory=lambda: os.getenv("TWILIO_ACCOUNT_SID", ""))
    twilio_token: str = field(default_factory=lambda: os.getenv("TWILIO_AUTH_TOKEN", ""))
    twilio_from: str = field(default_factory=lambda: os.getenv("TWILIO_FROM_NUMBER", ""))
    voice_test_number: str = field(default_factory=lambda: os.getenv("VOICE_TEST_NUMBER", ""))
    voice_any_hour: bool = field(default_factory=lambda: _b("VOICE_ANY_HOUR"))

    def check(self):
        if self.env == "production":
            missing = [n for n, v in (("APP_SECRET", self.app_secret), ("OPS_PASSWORD", self.ops_password)) if len(v) < 12]
            if missing:
                raise RuntimeError(f"Set {', '.join(missing)} (12+ characters) before running in production")


settings = Settings()
