"""
services/category_service.py

Business logic for managing user-defined income/expense categories,
including validation rules (name length, duplicate names, allowed types).
"""

import logging
from dataclasses import dataclass

from db.connection import Database
from db import queries
from config import MAX_CATEGORY_NAME_LENGTH

logger = logging.getLogger(__name__)

VALID_CATEGORY_TYPES = ("income", "expense")


class CategoryValidationError(Exception):
    """Raised when category input data fails validation rules."""


class CategoryNotFoundError(Exception):
    """Raised when a category does not exist or does not belong to the user."""


@dataclass(frozen=True)
class CategoryDTO:
    """Data transfer object representing a category."""
    id: int
    user_id: int
    name: str
    type: str


class CategoryService:
    """Encapsulates all category-related business logic (CRUD + validation)."""

    def __init__(self, db: Database) -> None:
        self._db = db

    async def get_categories(self, user_id: int, category_type: str | None = None) -> list[CategoryDTO]:
        """
        Retrieve categories for a user, optionally filtered by type.

        Args:
            user_id: The Telegram user ID.
            category_type: 'income', 'expense', or None for all categories.

        Returns:
            A list of CategoryDTO objects.

        Raises:
            CategoryValidationError: If category_type is provided but invalid.
        """
        async with self._db.pool.acquire() as conn:
            if category_type is None:
                rows = await conn.fetch(queries.GET_ALL_CATEGORIES_BY_USER, user_id)
            else:
                if category_type not in VALID_CATEGORY_TYPES:
                    raise CategoryValidationError(
                        f"Invalid category type: {category_type!r}"
                    )
                rows = await conn.fetch(
                    queries.GET_CATEGORIES_BY_USER_AND_TYPE, user_id, category_type
                )

        return [
            CategoryDTO(id=r["id"], user_id=r["user_id"], name=r["name"], type=r["type"])
            for r in rows
        ]

    async def get_category(self, category_id: int, user_id: int) -> CategoryDTO:
        """
        Fetch a single category, ensuring it belongs to the given user.

        Args:
            category_id: The category's primary key.
            user_id: The Telegram user ID that must own the category.

        Returns:
            CategoryDTO for the requested category.

        Raises:
            CategoryNotFoundError: If no matching category exists.
        """
        async with self._db.pool.acquire() as conn:
            row = await conn.fetchrow(queries.GET_CATEGORY_BY_ID, category_id, user_id)

        if row is None:
            raise CategoryNotFoundError(
                f"Category {category_id} not found for user {user_id}."
            )

        return CategoryDTO(id=row["id"], user_id=row["user_id"], name=row["name"], type=row["type"])

    async def create_category(self, user_id: int, name: str, category_type: str) -> CategoryDTO:
        """
        Create a new category for a user after validating input.

        Validation rules:
            - name must be non-empty after stripping whitespace
            - name must not exceed MAX_CATEGORY_NAME_LENGTH characters
            - category_type must be 'income' or 'expense'
            - name must be unique per user per type (case-insensitive)

        Args:
            user_id: The Telegram user ID.
            name: The desired category name.
            category_type: 'income' or 'expense'.

        Returns:
            The newly created CategoryDTO.

        Raises:
            CategoryValidationError: If any validation rule fails.
        """
        cleaned_name = name.strip()

        if not cleaned_name:
            raise CategoryValidationError("Category name cannot be empty.")

        if len(cleaned_name) > MAX_CATEGORY_NAME_LENGTH:
            raise CategoryValidationError(
                f"Category name cannot exceed {MAX_CATEGORY_NAME_LENGTH} characters."
            )

        if category_type not in VALID_CATEGORY_TYPES:
            raise CategoryValidationError(
                f"Category type must be one of {VALID_CATEGORY_TYPES}."
            )

        async with self._db.pool.acquire() as conn:
            exists = await conn.fetchval(
                queries.CHECK_CATEGORY_NAME_EXISTS, user_id, cleaned_name, category_type
            )
            if exists:
                raise CategoryValidationError(
                    f"A {category_type} category named '{cleaned_name}' already exists."
                )

            row = await conn.fetchrow(
                queries.CREATE_CATEGORY, user_id, cleaned_name, category_type
            )

        logger.info(
            "Created category id=%s name=%s type=%s for user=%s",
            row["id"], row["name"], row["type"], user_id,
        )

        return CategoryDTO(id=row["id"], user_id=row["user_id"], name=row["name"], type=row["type"])

    async def delete_category(self, category_id: int, user_id: int) -> None:
        """
        Delete a category owned by the user.

        Any transactions referencing this category will have their
        category_id set to NULL (see ON DELETE SET NULL in schema),
        preserving transaction history.

        Args:
            category_id: The category's primary key.
            user_id: The Telegram user ID that must own the category.

        Raises:
            CategoryNotFoundError: If the category does not exist or
                                    does not belong to the user.
        """
        # Verify ownership first so we can give a clear error message.
        await self.get_category(category_id, user_id)

        async with self._db.pool.acquire() as conn:
            await conn.execute(queries.DELETE_CATEGORY, category_id, user_id)

        logger.info("Deleted category id=%s for user=%s", category_id, user_id)
