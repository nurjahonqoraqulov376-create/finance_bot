"""
handlers/start.py

Handles the /start command: registers a new user or welcomes back an
existing one. Contains no business logic -- delegates entirely to
UserService.
"""

import logging

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, user_service: UserService) -> None:
    """
    Handle /start.

    Registers the user if they are new, or shows a welcome-back message
    if they already exist. Also displays a short overview of available
    commands.

    Args:
        message: The incoming /start message.
        user_service: Injected UserService instance (via middleware data).
    """
    if message.from_user is None:
        # Defensive guard: messages from channels/anonymous admins have no from_user.
        await message.answer("Unable to identify your account. Please try again from a private chat.")
        return

    user_id = message.from_user.id
    display_name = message.from_user.first_name or "there"

    _, was_created = await user_service.register_user(user_id, display_name)

    help_text = (
        "<b>📋 Available commands:</b>\n"
        "/add - Add a new income or expense transaction\n"
        "/stats - View this month's statistics\n"
        "/history - View your last 10 transactions\n"
        "/categories - Manage your categories\n"
        "/report - Download this month's CSV report\n"
        "/limit - Set a monthly spending limit for a category\n"
        "/monthly - Compare income & expenses for the last 3 months\n"
    )

    if was_created:
        await message.answer(
            f"👋 Welcome, <b>{display_name}</b>!\n\n"
            f"You've been successfully registered in the Finance Tracker Bot.\n\n"
            f"{help_text}"
        )
    else:
        await message.answer(
            f"👋 Welcome back, <b>{display_name}</b>!\n\n"
            f"You are already registered.\n\n"
            f"{help_text}"
        )
