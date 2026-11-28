"""Central place for app settings.

All secrets come from environment variables (loaded from a local .env file),
so no API key is ever written in the code or committed to git.
"""

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

# Read .env once when this module is imported. Real environment variables
# (e.g. set on Render/Railway) take priority over the file.
load_dotenv()

# Groq retires models from time to time, so the model is configurable via .env.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
# gpt-oss models "think" before answering; "low" keeps that fast and cheap.
# Use "none" for models that don't support reasoning effort.
DEFAULT_REASONING_EFFORT = "low"


class ConfigError(Exception):
    """Raised when a required setting is missing, with a clear fix-it message."""


@dataclass(frozen=True)
class Settings:
    groq_api_key: str
    groq_model: str
    groq_reasoning_effort: str
    supabase_url: str
    supabase_key: str
    # Fixed by the task brief: below 80 triggers exactly one revision pass.
    quality_threshold: int = 80
    max_revisions: int = 1


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(
            f"Missing required setting '{name}'. "
            "Copy .env.example to .env and fill in your values."
        )
    return value


@lru_cache
def get_settings() -> Settings:
    """Build settings on first use (not at import), so a missing key gives a
    clear error at the moment it's needed instead of crashing every import."""
    return Settings(
        groq_api_key=_require("GROQ_API_KEY"),
        groq_model=os.getenv("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL,
        groq_reasoning_effort=os.getenv("GROQ_REASONING_EFFORT", "").strip().lower()
        or DEFAULT_REASONING_EFFORT,
        supabase_url=_require("SUPABASE_URL"),
        supabase_key=_require("SUPABASE_KEY"),
    )
