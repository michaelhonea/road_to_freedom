"""Central configuration, loaded from environment variables (.env locally)."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


class Settings:
    app_name: str = os.getenv("APP_NAME", "Road to Freedom")
    church_name: str = os.getenv("CHURCH_NAME", "New Covenant Church of God")
    timezone: str = os.getenv("TIMEZONE", "America/New_York")

    # Database: SQLite by default; set DATABASE_URL to a Postgres URL in production
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")

    # Admin login (leaders). CHANGE THESE.
    admin_username: str = os.getenv("ADMIN_USERNAME", "admin")
    admin_password: str = os.getenv("ADMIN_PASSWORD", "change-me-now")
    secret_key: str = os.getenv("SECRET_KEY", "dev-only-change-me")

    # Twilio (SMS)
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from_number: str = os.getenv("TWILIO_FROM_NUMBER", "")
    twilio_messaging_service_sid: str = os.getenv("TWILIO_MESSAGING_SERVICE_SID", "")
    sms_dry_run: bool = os.getenv("SMS_DRY_RUN", "true").lower() == "true"

    # Email (Gmail SMTP with an App Password; leave EMAIL_DRY_RUN=true until tested)
    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    email_from: str = os.getenv("EMAIL_FROM", "")
    email_reply_to: str = os.getenv("EMAIL_REPLY_TO", "")
    email_dry_run: bool = os.getenv("EMAIL_DRY_RUN", "true").lower() == "true"

    # Anthropic direct (preferred when ANTHROPIC_API_KEY is set).
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL") or "claude-haiku-4-5"

    # OpenRouter (AI Q&A), used only when there is no Anthropic key. OPENR_API_KEY is preferred; OPENROUTER_API_KEY also works.
    openrouter_api_key: str = os.getenv("OPENR_API_KEY") or os.getenv("OPENROUTER_API_KEY", "")
    openrouter_model: str = os.getenv("OPNR_MODEL", "anthropic/claude-haiku-4.5")
    openrouter_base_url: str = os.getenv("OPNR_BASE_URL", "https://openrouter.ai/api/v1")

    # Daily note send time (local, 24h)
    daily_note_hour: int = int(os.getenv("DAILY_NOTE_HOUR", "7"))
    daily_note_minute: int = int(os.getenv("DAILY_NOTE_MINUTE", "30"))

    # Secret for /tasks/tick (only needed on hosts that sleep)
    cron_token: str = os.getenv("CRON_TOKEN", "")

    # Rate limit for public AI endpoint (questions per IP per hour)
    ask_limit_per_hour: int = int(os.getenv("ASK_LIMIT_PER_HOUR", "20"))

    # Meeting recordings (admin only). Point RECORDINGS_DIR at a persistent disk in production,
    # otherwise audio files are lost whenever the host redeploys or restarts.
    recordings_dir: Path = Path(os.getenv("RECORDINGS_DIR", "data/recordings"))
    # Post each new recording's AI summary to the public Community Notes page automatically.
    # Set COMMUNITY_NOTES_AUTO_POST=false to require a leader to press Post instead.
    community_notes_auto_post: bool = os.getenv("COMMUNITY_NOTES_AUTO_POST", "true").lower() == "true"
    # Shared code that lets members (not just leaders) record. Empty = members cannot record.
    member_record_code: str = os.getenv("MEMBER_RECORD_CODE", "")
    max_recording_mb: int = int(os.getenv("MAX_RECORDING_MB", "200"))

    content_dir: Path = BASE_DIR / "content"
    lessons_dir: Path = BASE_DIR / "content" / "lessons"
    reference_dir: Path = BASE_DIR / "content" / "reference"
    templates_dir: Path = BASE_DIR / "templates"
    static_dir: Path = BASE_DIR / "static"


settings = Settings()
