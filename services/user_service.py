"""
services/user_service.py

Business logic related to bot users. Handlers call into this service
to register users and check registration status; no SQL or Telegram
API code lives here directly (SQL is in db/queries.py).
"""

import logging
from dataclasses import dataclass
from datetime import datetime

from db.connection import Database
from db import queries

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserDTO:
    """Data transfer object representing a registered user."""
    id: int
    name: str
    created_at: datetime


class UserService:
    """Encapsulates all user-related business logic."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get_user(self, user_id: int) -> UserDTO | None:
        """
        Fetch a user by their Telegram ID.

        Args:
            user_id: The Telegram user ID.

        Returns:
            UserDTO if the user exists, otherwise None.
        """
        async with self._db.pool.acquire() as conn:
            row = await conn.fetchrow(queries.GET_USER_BY_ID, user_id)

        if row is None:
            return None

        return UserDTO(id=row["id"], name=row["name"], created_at=row["created_at"])

    async def is_registered(self, user_id: int) -> bool:
        """
        Check whether a user is already registered.

        Args:
            user_id: The Telegram user ID.

        Returns:
            True if the user exists in the database, False otherwise.
        """
        user = await self.get_user(user_id)
        return user is not None

    async def register_user(self, user_id: int, name: str) -> tuple[UserDTO, bool]:
        """
        Register a new user, or return the existing one.

        Uses ON CONFLICT DO NOTHING at the database level, so this method
        is safe to call even if the user already exists (no duplicate
        registration errors).

        Args:
            user_id: The Telegram user ID.
            name: The user's display name (first name from Telegram).

        Returns:
            A tuple of (UserDTO, was_created) where was_created is True
            if a new row was inserted, and False if the user already existed.
        """
        async with self._db.pool.acquire() as conn:
            row = await conn.fetchrow(queries.CREATE_USER, user_id, name)

        if row is not None:
            # New user was created.
            logger.info("Registered new user: id=%s name=%s", user_id, name)
            return (
                UserDTO(id=row["id"], name=row["name"], created_at=row["created_at"]),
                True,
            )

        # User already existed -- fetch their existing record.
        existing = await self.get_user(user_id)
        if existing is None:
            # This should not happen, but guard against race conditions.
            raise RuntimeError(
                f"Failed to register or retrieve user {user_id} after conflict."
            )
        return existing, False
