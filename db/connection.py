"""
db/connection.py

Manages the lifecycle of the asyncpg PostgreSQL connection pool.

The pool is created once on application startup and closed once on
shutdown. All other modules obtain connections from this pool via
Database.pool, never by creating new connections directly.
"""

import logging

import asyncpg

from config import DB_CONFIG

logger = logging.getLogger(__name__)


class Database:
    """
    Wrapper around an asyncpg connection pool.

    This class follows the Singleton-like usage pattern: a single
    instance is created in bot.py and passed (via dependency injection)
    to services that need database access.
    """

    def __init__(self) -> None:
        # The pool is None until connect() is called.
        self._pool: asyncpg.Pool | None = None

    @property
    def pool(self) -> asyncpg.Pool:
        """
        Return the active connection pool.

        Raises:
            RuntimeError: If accessed before connect() has been called.
                          This prevents subtle bugs where a service tries
                          to query the database before the pool exists.
        """
        if self._pool is None:
            raise RuntimeError(
                "Database pool is not initialized. Call connect() first."
            )
        return self._pool

    async def connect(self) -> None:
        """
        Create the asyncpg connection pool.

        Called once during bot startup (on_startup handler in bot.py).
        Uses sensible pool size limits suitable for a small-to-medium
        production bot; adjust min_size/max_size based on load.
        """
        logger.info("Connecting to PostgreSQL database...")
        try:
            self._pool = await asyncpg.create_pool(
                dsn=DB_CONFIG.dsn,
                min_size=2,
                max_size=10,
                command_timeout=60,
            )
            logger.info("PostgreSQL connection pool established successfully.")
        except Exception as exc:
            # Fail fast and loudly: without a DB connection the bot cannot
            # function. We log the error and re-raise so startup aborts.
            logger.error("Failed to connect to PostgreSQL: %s", exc, exc_info=True)
            raise

    async def disconnect(self) -> None:
        """
        Close the asyncpg connection pool gracefully.

        Called once during bot shutdown (on_shutdown handler in bot.py).
        """
        if self._pool is not None:
            logger.info("Closing PostgreSQL connection pool...")
            await self._pool.close()
            self._pool = None
            logger.info("PostgreSQL connection pool closed.")

    async def init_schema(self) -> None:
        """
        Initialize the database schema if it does not already exist.

        This creates the users, categories, and transactions tables
        using IF NOT EXISTS so it is safe to run on every startup.
        This makes local development and first-time deployment easier,
        while schema.sql remains the canonical reference for manual setup.
        """
        schema_sql = """
        CREATE TABLE IF NOT EXISTS users (
            id BIGINT PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            created_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS categories (
            id SERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
            name VARCHAR(50) NOT NULL,
            type VARCHAR(10) NOT NULL CHECK (type IN ('income', 'expense'))
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id SERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
            category_id INT REFERENCES categories(id) ON DELETE SET NULL,
            amount NUMERIC(12, 2) NOT NULL,
            note TEXT,
            created_at TIMESTAMP DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS category_limits (
            id SERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
            category_id INT REFERENCES categories(id) ON DELETE CASCADE,
            monthly_limit NUMERIC(12, 2) NOT NULL,
            UNIQUE (user_id, category_id)
        );

        CREATE INDEX IF NOT EXISTS idx_transactions_user_id
            ON transactions(user_id);

        CREATE INDEX IF NOT EXISTS idx_transactions_created_at
            ON transactions(created_at);

        CREATE INDEX IF NOT EXISTS idx_categories_user_id
            ON categories(user_id);
        """
        async with self.pool.acquire() as connection:
            await connection.execute(schema_sql)
        logger.info("Database schema verified/initialized.")
