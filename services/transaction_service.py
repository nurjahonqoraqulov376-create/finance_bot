"""
services/transaction_service.py

Business logic for recording transactions, computing monthly statistics,
retrieving transaction history, generating CSV reports, checking spending
limits, and computing multi-month comparisons.
"""

import csv
import io
import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

from db.connection import Database
from db import queries
from config import MAX_NOTE_LENGTH, HISTORY_LIMIT, MONTHLY_COMPARISON_MONTHS

logger = logging.getLogger(__name__)


class TransactionValidationError(Exception):
    """Raised when transaction input data fails validation rules."""


@dataclass(frozen=True)
class TransactionDTO:
    """Data transfer object representing a single transaction."""
    id: int
    user_id: int
    category_id: int | None
    amount: Decimal
    note: str | None
    created_at: datetime


@dataclass(frozen=True)
class TransactionHistoryItem:
    """Data transfer object representing a transaction with category info, for display."""
    id: int
    amount: Decimal
    note: str | None
    created_at: datetime
    category_name: str | None
    category_type: str | None


@dataclass(frozen=True)
class MonthlySummary:
    """Data transfer object representing the current month's income/expense summary."""
    total_income: Decimal
    total_expense: Decimal

    @property
    def net_balance(self) -> Decimal:
        """Net balance = income minus expenses for the period."""
        return self.total_income - self.total_expense


@dataclass(frozen=True)
class MonthlyComparisonItem:
    """Data transfer object representing one month's totals for comparison."""
    month: datetime
    total_income: Decimal
    total_expense: Decimal

    @property
    def net_balance(self) -> Decimal:
        return self.total_income - self.total_expense


@dataclass(frozen=True)
class LimitCheckResult:
    """Result of checking a category's spending against its monthly limit."""
    category_id: int
    category_name: str
    limit: Decimal
    spent: Decimal
    exceeded: bool

    @property
    def remaining(self) -> Decimal:
        return self.limit - self.spent


class TransactionService:
    """Encapsulates all transaction-related business logic."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def parse_amount(raw_amount: str) -> Decimal:
        """
        Parse and validate a user-supplied amount string.

        Accepts comma or dot as decimal separator. Rejects negative,
        zero, or non-numeric values.

        Args:
            raw_amount: The raw text entered by the user.

        Returns:
            A positive Decimal representing the amount, rounded to 2 places.

        Raises:
            TransactionValidationError: If the input is not a valid
                                         positive number.
        """
        normalized = raw_amount.strip().replace(",", ".")

        try:
            amount = Decimal(normalized)
        except (InvalidOperation, ValueError):
            raise TransactionValidationError(
                "Please enter a valid number (e.g. 150 or 99.50)."
            )

        if amount <= 0:
            raise TransactionValidationError(
                "Amount must be greater than zero."
            )

        # Round to 2 decimal places to match NUMERIC(12,2) column precision.
        return amount.quantize(Decimal("0.01"))

    @staticmethod
    def validate_note(raw_note: str) -> str | None:
        """
        Validate and normalize a transaction note.

        Args:
            raw_note: The raw text entered by the user, or '-'/'skip' to
                       indicate no note.

        Returns:
            The cleaned note string, or None if the user skipped it.

        Raises:
            TransactionValidationError: If the note exceeds the max length.
        """
        cleaned = raw_note.strip()

        if cleaned in ("-", "", "/skip", "skip"):
            return None

        if len(cleaned) > MAX_NOTE_LENGTH:
            raise TransactionValidationError(
                f"Note cannot exceed {MAX_NOTE_LENGTH} characters."
            )

        return cleaned

    async def add_transaction(
        self,
        user_id: int,
        category_id: int,
        amount: Decimal,
        note: str | None,
    ) -> TransactionDTO:
        """
        Persist a new transaction.

        Args:
            user_id: The Telegram user ID.
            category_id: The category this transaction belongs to.
            amount: A positive Decimal amount (already validated).
            note: An optional note string.

        Returns:
            The newly created TransactionDTO.
        """
        async with self._db.pool.acquire() as conn:
            row = await conn.fetchrow(
                queries.CREATE_TRANSACTION, user_id, category_id, amount, note
            )

        logger.info(
            "Created transaction id=%s user=%s category=%s amount=%s",
            row["id"], user_id, category_id, amount,
        )

        return TransactionDTO(
            id=row["id"],
            user_id=row["user_id"],
            category_id=row["category_id"],
            amount=row["amount"],
            note=row["note"],
            created_at=row["created_at"],
        )

    async def get_recent_transactions(
        self, user_id: int, limit: int = HISTORY_LIMIT
    ) -> list[TransactionHistoryItem]:
        """
        Fetch the most recent transactions for a user, newest first.

        Args:
            user_id: The Telegram user ID.
            limit: Maximum number of transactions to return.

        Returns:
            A list of TransactionHistoryItem objects.
        """
        async with self._db.pool.acquire() as conn:
            rows = await conn.fetch(queries.GET_RECENT_TRANSACTIONS, user_id, limit)

        return [
            TransactionHistoryItem(
                id=r["id"],
                amount=r["amount"],
                note=r["note"],
                created_at=r["created_at"],
                category_name=r["category_name"],
                category_type=r["category_type"],
            )
            for r in rows
        ]

    async def get_monthly_summary(self, user_id: int) -> MonthlySummary:
        """
        Compute the current calendar month's income/expense totals.

        Args:
            user_id: The Telegram user ID.

        Returns:
            A MonthlySummary with total_income and total_expense.
        """
        async with self._db.pool.acquire() as conn:
            row = await conn.fetchrow(queries.GET_MONTHLY_SUMMARY, user_id)

        return MonthlySummary(
            total_income=row["total_income"],
            total_expense=row["total_expense"],
        )

    async def get_monthly_comparison(
        self, user_id: int, months: int = MONTHLY_COMPARISON_MONTHS
    ) -> list[MonthlyComparisonItem]:
        """
        Compute income/expense totals grouped by month for the last N months.

        Args:
            user_id: The Telegram user ID.
            months: How many months back to include.

        Returns:
            A list of MonthlyComparisonItem, most recent month first.
        """
        async with self._db.pool.acquire() as conn:
            rows = await conn.fetch(queries.GET_MONTHLY_COMPARISON, user_id, months)

        return [
            MonthlyComparisonItem(
                month=r["month"],
                total_income=r["total_income"],
                total_expense=r["total_expense"],
            )
            for r in rows
        ]

    async def generate_monthly_csv_report(self, user_id: int) -> io.BytesIO:
        """
        Generate a CSV report of the current month's transactions.

        Args:
            user_id: The Telegram user ID.

        Returns:
            A BytesIO buffer containing UTF-8 encoded CSV data, positioned
            at the start, ready to be sent as a Telegram document.
        """
        async with self._db.pool.acquire() as conn:
            rows = await conn.fetch(queries.GET_MONTHLY_TRANSACTIONS_FOR_EXPORT, user_id)

        text_buffer = io.StringIO()
        writer = csv.writer(text_buffer)
        writer.writerow(["Date", "Category", "Type", "Amount", "Note"])

        for r in rows:
            writer.writerow([
                r["created_at"].strftime("%Y-%m-%d %H:%M"),
                r["category_name"] or "Uncategorized",
                r["category_type"] or "",
                f"{r['amount']:.2f}",
                r["note"] or "",
            ])

        # Convert to bytes for sending as a Telegram document.
        byte_buffer = io.BytesIO(text_buffer.getvalue().encode("utf-8"))
        byte_buffer.seek(0)
        return byte_buffer

    async def set_category_limit(
        self, user_id: int, category_id: int, monthly_limit: Decimal
    ) -> None:
        """
        Set (or update) the monthly spending limit for a category.

        Args:
            user_id: The Telegram user ID.
            category_id: The category to apply the limit to.
            monthly_limit: A positive Decimal limit amount.

        Raises:
            TransactionValidationError: If monthly_limit is not positive.
        """
        if monthly_limit <= 0:
            raise TransactionValidationError("Limit must be greater than zero.")

        async with self._db.pool.acquire() as conn:
            await conn.execute(
                queries.UPSERT_CATEGORY_LIMIT, user_id, category_id, monthly_limit
            )

        logger.info(
            "Set monthly limit for user=%s category=%s limit=%s",
            user_id, category_id, monthly_limit,
        )

    async def check_category_limit(
        self, user_id: int, category_id: int, category_name: str
    ) -> LimitCheckResult | None:
        """
        Check current month's spending in a category against its limit.

        Args:
            user_id: The Telegram user ID.
            category_id: The category to check.
            category_name: The category's display name (for the result).

        Returns:
            A LimitCheckResult if a limit is set for this category,
            otherwise None (meaning no limit configured -> nothing to check).
        """
        async with self._db.pool.acquire() as conn:
            limit_value = await conn.fetchval(
                queries.GET_CATEGORY_LIMIT, user_id, category_id
            )

            if limit_value is None:
                return None

            spent = await conn.fetchval(
                queries.GET_CATEGORY_SPENT_THIS_MONTH, user_id, category_id
            )

        return LimitCheckResult(
            category_id=category_id,
            category_name=category_name,
            limit=limit_value,
            spent=spent,
            exceeded=spent > limit_value,
        )

    async def get_all_limits(self, user_id: int) -> list[dict]:
        """
        Fetch all configured category limits for a user.

        Args:
            user_id: The Telegram user ID.

        Returns:
            A list of dicts with keys: category_id, category_name, monthly_limit.
        """
        async with self._db.pool.acquire() as conn:
            rows = await conn.fetch(queries.GET_ALL_LIMITS_FOR_USER, user_id)

        return [dict(r) for r in rows]
