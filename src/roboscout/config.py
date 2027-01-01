"""Application configuration powered by pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Safety gate: dry-run is ON by default.
    dry_run: bool = Field(default=True, description="Simulate sends without calling Gmail API.")

    # Local paths
    data_dir: Path = Field(default=Path("data"))
    resume_path: Path = Field(default=Path("data/resume.pdf"))
    db_path: Path = Field(default=Path("data/roboscout.db"))
    log_dir: Path = Field(default=Path("data/logs"))
    secrets_dir: Path = Field(default=Path("secrets"))

    # Candidate defaults
    candidate_grad_year: int = Field(default=2028, ge=2020, le=2035)
    target_countries: str = Field(default="IN,DE,CH,NL,SG")

    # APIs (never logged)
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")
    tavily_api_key: str = Field(default="")
    tavily_max_results_per_query: int = Field(default=8, ge=1, le=20)

    # Network & retry limits
    http_timeout_seconds: float = Field(default=20.0, gt=1.0, le=120.0)
    max_retries: int = Field(default=3, ge=1, le=6)
    enable_playwright_fallback: bool = Field(default=True)
    playwright_timeout_ms: int = Field(default=25000, ge=3000, le=120000)
    max_jobs_per_run: int = Field(default=100, ge=1, le=500)

    # Daily discovery schedule (never sends emails)
    discovery_schedule_hour: int = Field(default=9, ge=0, le=23)
    discovery_schedule_minute: int = Field(default=0, ge=0, le=59)

    # Gmail OAuth paths
    gmail_credentials_path: Path = Field(default=Path("secrets/credentials.json"))
    gmail_token_path: Path = Field(default=Path("secrets/token.json"))
    gmail_sender_name: str = Field(default="")
    gmail_sender_email: str = Field(default="")

    @field_validator("target_countries")
    @classmethod
    def _validate_countries(cls, value: str) -> str:
        allowed = {"IN", "DE", "CH", "NL", "SG"}
        parts = [p.strip().upper() for p in value.split(",") if p.strip()]
        invalid = [p for p in parts if p not in allowed]
        if invalid:
            raise ValueError(f"Unsupported target country codes: {invalid}")
        return ",".join(parts)

    @property
    def target_country_list(self) -> List[str]:
        return [c.strip().upper() for c in self.target_countries.split(",") if c.strip()]

    def resolve_path(self, path: Path) -> Path:
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    def ensure_directories(self) -> None:
        self.resolve_path(self.data_dir).mkdir(parents=True, exist_ok=True)
        self.resolve_path(self.log_dir).mkdir(parents=True, exist_ok=True)
        self.resolve_path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.resolve_path(self.secrets_dir).mkdir(parents=True, exist_ok=True)

    def non_secret_summary(self) -> dict:
        """Safe configuration view for UI/logging without exposing API keys."""
        return {
            "dry_run": self.dry_run,
            "gemini_model": self.gemini_model,
            "gemini_api_key_configured": bool(self.gemini_api_key.strip()),
            "tavily_api_key_configured": bool(self.tavily_api_key.strip()),
            "gmail_credentials_exists": self.resolve_path(self.gmail_credentials_path).exists(),
            "gmail_token_exists": self.resolve_path(self.gmail_token_path).exists(),
            "resume_exists": self.resolve_path(self.resume_path).exists(),
            "target_countries": self.target_country_list,
            "candidate_grad_year": self.candidate_grad_year,
            "max_retries": self.max_retries,
            "max_jobs_per_run": self.max_jobs_per_run,
            "playwright_fallback": self.enable_playwright_fallback,
            "db_path": str(self.resolve_path(self.db_path)),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
