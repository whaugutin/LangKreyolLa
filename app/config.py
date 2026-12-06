"""Application settings, read from environment variables and `.env`.

Never put a key in the code. Variables use the LANGKREYOLLA_ prefix.
"""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK_HOST = "127.0.0.1"
_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LANGKREYOLLA_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    backend_host: str = LOOPBACK_HOST
    backend_port: int = Field(default=8765, ge=1024, le=65535)
    log_level: str = "INFO"
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    tts_model_dir: str | None = None
    tts_voice: str = "female1"
    asr_model_dir: str | None = None
    llama_cpp_dir: str | None = None

    @field_validator("backend_host")
    @classmethod
    def _loopback_only(cls, value: str) -> str:
        if value != LOOPBACK_HOST:
            raise ValueError(f"the backend must listen on {LOOPBACK_HOST} only")
        return value

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_LOG_LEVELS)}")
        return level

    @property
    def backend_url(self) -> str:
        return f"http://{self.backend_host}:{self.backend_port}"


@lru_cache
def get_settings() -> Settings:
    return Settings()