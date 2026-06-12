"""
bot.py

Application entry point.

Responsibilities:
    - Configure structured logging (console + file).
    - Create the aiogram Bot and Dispatcher.
    - Initialize the PostgreSQL connection pool and schema.
    - Inject service instances (UserService, CategoryService,
      TransactionService) into handler calls via a custom middleware
      (dependency injection pattern -- handlers receive services as
      keyword arguments, never instantiate them directly).
    - Register all routers from the handlers package.
    - Register a global error handler.
    - Run the bot using long polling.
    - Gracefully close the DB pool on shutdown.
"""

import asyncio
import logging
import logging.handlers
import sys
from typing import Any, Awaitable, Callable

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, TelegramObject, Update

from config import BOT_CONFIG, LOG_FILE_PATH, LOG_LEVEL
from db.connection import Database
from handlers import categories, start, stats, transactions
from services.category_service import CategoryService
from services.transaction_service import TransactionService
from services.user_service import UserService


def setup_logging() -> None:
    """
    Configure structured logging to both console and a rotating file.

    Log format includes timestamp, logger name, level, and message,
    which is sufficient for debugging production issues without being
    overly verbose.
    """
    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    formatter = logging.Formatter(log_format)

    root_logger = logging.getLogger()
    root_logger.setLevel(LOG_LEVEL)

    # Console handler -- useful when running under systemd (journalctl)
    # or in a screen session during development.
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Rotating file handler -- keeps log files from growing unbounded.
    # 5 MB per file, keep 5 backups (~25 MB total max).
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE_PATH, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    # Reduce noise from third-party libraries while keeping our own logs verbose.
    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("asyncpg").setLevel(logging.WARNING)


class CommandResetMiddleware:
    """
    Clears any active FSM state whenever the incoming message is a bot
    command (text starting with '/').

    Without this, a user stuck mid-flow in /add (e.g. waiting_for_amount)
    who sends /stats, /history, /categories, etc. would have that command
    text intercepted by the FSM-state handler (which only filters on
    F.text, not on command-ness), producing a confusing "please enter a
    valid number" loop instead of running the requested command.

    Clearing state here -- in an outer middleware that runs before
    aiogram resolves which handler to call -- ensures command handlers
    (which have no FSM state filter) always take priority over stale
    FSM-state handlers.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.text and event.text.startswith("/"):
            state: FSMContext | None = data.get("state")
            if state is not None:
                await state.clear()

        return await handler(event, data)


class ServicesMiddleware:
    """
    Dependency-injection middleware.

    Injects shared service instances into the handler's keyword arguments
    so handlers never construct services themselves (Dependency Inversion
    Principle). All handlers declare the services they need as typed
    parameters (e.g. `transaction_service: TransactionService`) and
    aiogram's middleware/filter resolution passes them through `data`.
    """

    def __init__(
        self,
        user_service: UserService,
        category_service: CategoryService,
        transaction_service: TransactionService,
    ) -> None:
        self._user_service = user_service
        self._category_service = category_service
        self._transaction_service = transaction_service

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["user_service"] = self._user_service
        data["category_service"] = self._category_service
        data["transaction_service"] = self._transaction_service
        return await handler(event, data)


def setup_dispatcher(
    user_service: UserService,
    category_service: CategoryService,
    transaction_service: TransactionService,
) -> Dispatcher:
    """
    Create the Dispatcher, register middleware, routers, and the
    global error handler.

    Args:
        user_service: Shared UserService instance.
        category_service: Shared CategoryService instance.
        transaction_service: Shared TransactionService instance.

    Returns:
        A fully configured Dispatcher ready for polling.
    """
    dp = Dispatcher()

    # Outer middleware: runs before FSM-state-based filtering, so that
    # any incoming command (/stats, /history, /categories, /add, etc.)
    # always clears stale FSM state and reaches its intended command
    # handler, even if the user was mid-flow in another FSM (e.g. /add).
    dp.message.outer_middleware(CommandResetMiddleware())

    # Register DI middleware on both message and callback_query updates,
    # since handlers in both categories use injected services.
    services_middleware = ServicesMiddleware(
        user_service=user_service,
        category_service=category_service,
        transaction_service=transaction_service,
    )
    dp.message.middleware(services_middleware)
    dp.callback_query.middleware(services_middleware)

    # Register feature routers. Order matters only where filters could
    # overlap; here each router's filters are specific enough to avoid
    # ambiguity (commands vs. distinct callback_data prefixes vs. FSM states).
    dp.include_router(start.router)
    dp.include_router(transactions.router)
    dp.include_router(categories.router)
    dp.include_router(stats.router)

    # Global error handler -- catches any exception raised inside handlers
    # that wasn't already handled locally, logs it, and (if possible)
    # informs the user without leaking internals.
    @dp.errors()
    async def global_error_handler(event: Update, exception: Exception) -> bool:
        logger = logging.getLogger("bot.errors")
        logger.error(
            "Unhandled exception while processing update %s: %s",
            event.update_id, exception, exc_info=True,
        )

        # Try to notify the user that something went wrong, if we can
        # identify a chat to reply to.
        try:
            if event.message is not None:
                await event.message.answer(
                    "⚠️ Something went wrong while processing your request. "
                    "Please try again later."
                )
            elif event.callback_query is not None and event.callback_query.message is not None:
                await event.callback_query.answer(
                    "⚠️ Something went wrong. Please try again.", show_alert=True
                )
        except TelegramAPIError:
            # If we can't even send the error message, just log it.
            logger.error("Failed to notify user about the error.", exc_info=True)

        # Returning True marks the update as handled, preventing aiogram
        # from propagating the exception further.
        return True

    return dp


async def main() -> None:
    """
    Application entry point.

    Sets up logging, the database connection pool, services, dispatcher,
    and runs the bot via long polling until interrupted.
    """
    setup_logging()
    logger = logging.getLogger("bot")
    logger.info("Starting Finance Tracker Bot...")

    bot = Bot(
        token=BOT_CONFIG.token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    database = Database()

    try:
        await database.connect()
        await database.init_schema()
    except Exception:
        logger.critical("Fatal error during database initialization. Exiting.", exc_info=True)
        await bot.session.close()
        return

    # Instantiate services once and share them across all handler calls
    # via the DI middleware.
    user_service = UserService(database)
    category_service = CategoryService(database)
    transaction_service = TransactionService(database)

    dp = setup_dispatcher(user_service, category_service, transaction_service)

    try:
        # Drop any pending updates accumulated while the bot was offline,
        # to avoid processing a backlog of stale commands on restart.
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Bot is now polling for updates...")
        await dp.start_polling(bot)
    except Exception:
        logger.critical("Fatal error during polling. Shutting down.", exc_info=True)
    finally:
        logger.info("Shutting down: closing database pool and bot session...")
        await database.disconnect()
        await bot.session.close()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.getLogger("bot").info("Bot stopped by user (KeyboardInterrupt).")
