"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for KagazSetu."""

    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False, extra="ignore")

    app_name: str = "KagazSetu"
    app_version: str = "1.0.0"

    # Execution mode: "gcp" (live Vertex AI / Firestore / GCS) or "local" (offline/mock friendly)
    kagazsetu_mode: str = "local"

    # GCP settings
    google_cloud_project: str = "geminisprint26del-4686"
    google_cloud_location: str = "asia-south1"
    gemini_location: str = "global"
    google_genai_use_enterprise: bool = True

    # Current recommended Gemini models (per Google Gen AI SDK skill — never deprecated 2.x/1.x)
    gemini_model_primary: str = "gemini-4-hydrogen"
    gemini_model_lite: str = "gemini-3.5-flash-lite"

    # Speech-to-Text v2 Chirp 3 settings (Preview in asia-south1; fallback to Gemini audio)
    stt_enable_chirp3: bool = True
    stt_location: str = "asia-south1"

    # Storage & data
    gcs_staging_bucket: str = "kagazsetu-staging-geminisprint26del-4686"
    firestore_database: str = "(default)"

    # Guardrails & cost controls
    max_upload_bytes: int = 4 * 1024 * 1024  # 4 MB per file
    rate_limit_per_minute: int = 20
    operator_token: str = ""  # Mounted from Secret Manager on Cloud Run (optional)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
