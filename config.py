"""
config.py

Centralized configuration module.
Loads all sensitive and environment-specific settings from a .env file
using python-dotenv. No secrets are hardcoded anywhere in the codebase.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

# Load variables from .env into the process environment.
# This must happen before we read any os.environ values below.
load_dotenv()


@dataclass(frozen=True)
class BotConfig:
    """Immutable configuration container for the Telegram bot."""
    token: str


@dataclass(frozen=True)
class DatabaseConfig:
    """Immutable configuration container for PostgreSQL connection settings."""
    host: str
    port: int
    name: str
    user: str
    password: str

    @property
    def dsn(self) -> str:
        """
        Build a PostgreSQL DSN string usable by asyncpg.

        Returns:
            str: A connection string in the form
                 postgresql://user:password@host:port/dbname
        """
        return (
            f"postgresql://{self.user}:{self.password}"
            f"@{self.host}:{self.port}/{self.name}"
        )


def _require_env(key: str) -> str:
    """
    Fetch a required environment variable or raise a clear error.

    Args:
        key: The name of the environment variable.

    Returns:
        str: The value of the environment variable.

    Raises:
        RuntimeError: If the variable is not set, to fail fast on
                      misconfiguration instead of crashing later with
                      a confusing error deep inside the application.
    """
    value = os.getenv(key)
    if value is None or value.strip() == "":
        raise RuntimeError(
            f"Missing required environment variable: {key}. "
            f"Check your .env file against .env.example."
        )
    return value


# Bot configuration loaded once at import time.
BOT_CONFIG = BotConfig(
    token=_require_env("BOT_TOKEN"),
)

# Database configuration loaded once at import time.
DB_CONFIG = DatabaseConfig(
    host=_require_env("DB_HOST"),
    port=int(_require_env("DB_PORT")),
    name=_require_env("DB_NAME"),
    user=_require_env("DB_USER"),
    password=_require_env("DB_PASS"),
)

# Logging configuration constants.
LOG_FILE_PATH = "bot.log"
LOG_LEVEL = "INFO"

# Business logic constants.
MAX_NOTE_LENGTH = 255
MAX_CATEGORY_NAME_LENGTH = 50
HISTORY_LIMIT = 10
MONTHLY_COMPARISON_MONTHS = 3
