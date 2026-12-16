import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=BACKEND_ENV_FILE)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_CLOUDFLARE_IMAGE_MODEL = "@cf/black-forest-labs/flux-1-schnell"
DEFAULT_CAMPAIGN_IMAGE_STORAGE_DIR = (
    Path(__file__).resolve().parents[2] / "storage" / "campaign-images"
)
DEFAULT_SOCIAL_POST_IMAGE_STORAGE_DIR = (
    Path(__file__).resolve().parents[2] / "storage" / "social-post-images"
)
DEFAULT_IMPORT_PREVIEW_STORAGE_DIR = (
    Path(__file__).resolve().parents[2] / "storage" / "import-previews"
)
MAX_CONVERSATION_CONTENT_LENGTH = 12_000
MAX_ASSISTANT_HISTORY_MESSAGES = 20
MAX_ASSISTANT_HISTORY_CHARS = 24_000
DEFAULT_CORS_ORIGINS = (
    "https://bizz-growth-ai-beta.vercel.app",
    "https://bizz-growth-83oiwt10e-bizz-growth-ai.vercel.app",
)
DEVELOPMENT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)


def _boolean_setting(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes"}:
        return True
    if normalized in {"0", "false", "no"}:
        return False
    raise ValueError(f"{name} must be true or false.")


def _parse_cors_origins(value: str) -> tuple[str, ...]:
    origins = tuple(origin.strip() for origin in value.split(",") if origin.strip())
    if "*" in origins:
        raise ValueError("CORS_ORIGINS must not contain '*' when credentials are enabled.")
    return origins


def _configured_cors_origins(environment: str) -> tuple[str, ...]:
    configured = _parse_cors_origins(os.getenv("CORS_ORIGINS", ""))
    defaults = DEFAULT_CORS_ORIGINS
    if environment.strip().lower() in {"development", "test"}:
        defaults += DEVELOPMENT_CORS_ORIGINS
    else:
        configured = tuple(
            origin for origin in configured if origin not in DEVELOPMENT_CORS_ORIGINS
        )
        if any(origin.startswith("http://") for origin in configured):
            raise ValueError("Production CORS origins must use HTTPS.")
    return tuple(dict.fromkeys((*defaults, *configured)))


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "BizzGrowth AI API")
    environment: str = os.getenv("ENVIRONMENT", "development")
    session_cookie_secure: bool = _boolean_setting(
        "SESSION_COOKIE_SECURE",
        os.getenv("ENVIRONMENT", "development").strip().lower()
        not in {"development", "test"},
    )
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./bizzgrowth.db")
    api_prefix: str = os.getenv("API_PREFIX", "/api")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "").strip()
    groq_model: str = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
    groq_timeout_seconds: float = float(os.getenv("GROQ_TIMEOUT_SECONDS", "45"))
    brevo_api_key: str = os.getenv("BREVO_API_KEY", "").strip()
    email_from: str = os.getenv("EMAIL_FROM", "").strip()
    email_from_name: str = os.getenv("EMAIL_FROM_NAME", "").strip()
    otp_hash_secret: str = os.getenv("OTP_HASH_SECRET", "").strip()
    cloudflare_account_id: str = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cloudflare_api_token: str = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    cloudflare_image_model: str = (
        os.getenv("CLOUDFLARE_IMAGE_MODEL", DEFAULT_CLOUDFLARE_IMAGE_MODEL).strip()
        or DEFAULT_CLOUDFLARE_IMAGE_MODEL
    )
    cloudflare_image_timeout_seconds: float = float(
        os.getenv("CLOUDFLARE_IMAGE_TIMEOUT_SECONDS", "90")
    )
    campaign_image_storage_dir: Path = Path(
        os.getenv(
            "CAMPAIGN_IMAGE_STORAGE_DIR",
            str(DEFAULT_CAMPAIGN_IMAGE_STORAGE_DIR),
        )
    ).expanduser().resolve()
    social_post_image_storage_dir: Path = Path(
        os.getenv(
            "SOCIAL_POST_IMAGE_STORAGE_DIR",
            str(DEFAULT_SOCIAL_POST_IMAGE_STORAGE_DIR),
        )
    ).expanduser().resolve()
    import_preview_storage_dir: Path = Path(
        os.getenv(
            "IMPORT_PREVIEW_STORAGE_DIR",
            str(DEFAULT_IMPORT_PREVIEW_STORAGE_DIR),
        )
    ).expanduser().resolve()
    cors_origins: tuple[str, ...] = _configured_cors_origins(
        os.getenv("ENVIRONMENT", "development")
    )

    def __post_init__(self) -> None:
        if (
            self.environment.strip().lower() not in {"development", "test"}
            and not self.session_cookie_secure
        ):
            raise ValueError(
                "SESSION_COOKIE_SECURE must be true outside development and test."
            )

settings = Settings()
