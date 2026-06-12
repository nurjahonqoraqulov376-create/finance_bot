"""
handlers/categories.py

Handles /categories: a full CRUD interface for income/expense categories,
driven entirely by InlineKeyboardMarkup callbacks plus a short FSM flow
for entering a new category's name.
"""

import logging

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from handlers.states import AddCategoryStates
from keyboards.inline import (
    cancel_keyboard,
    categories_root_keyboard,
    category_list_keyboard,
)
from services.category_service import (
    CategoryService,
    CategoryNotFoundError,
    CategoryValidationError,
)

logger = logging.getLogger(__name__)

router = Router(name="categories")


# ---------------------------------------------------------------------------
# ROOT MENU
# ---------------------------------------------------------------------------

@router.message(Command("categories"))
async def cmd_categories(message: Message, state: FSMContext) -> None:
    """Display the root /categories menu."""
    await state.clear()
    await message.answer(
        "<b>📂 Category management</b>\n\n"
        "Choose what you'd like to do:",
        reply_markup=categories_root_keyboard(),
    )


@router.callback_query(F.data == "catback")
async def back_to_root(callback: CallbackQuery, state: FSMContext) -> None:
    """Return to the root /categories menu from any sub-view."""
    await state.clear()

    if callback.message is not None:
        await callback.message.edit_text(
            "<b>📂 Category management</b>\n\n"
            "Choose what you'd like to do:",
            reply_markup=categories_root_keyboard(),
        )

    await callback.answer()


# ---------------------------------------------------------------------------
# VIEW CATEGORIES (LIST + DELETE)
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("catlist:"))
async def list_categories(callback: CallbackQuery, category_service: CategoryService) -> None:
    """
    Show all categories of the chosen type (income/expense), each with
    a delete button.
    """
    if callback.data is None or callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    category_type = callback.data.split(":", maxsplit=1)[1]
    user_id = callback.from_user.id

    categories = await category_service.get_categories(user_id, category_type)

    type_label = "💰 Income" if category_type == "income" else "💸 Expense"

    if not categories:
        text = f"<b>{type_label} categories</b>\n\nYou don't have any yet."
    else:
        text = f"<b>{type_label} categories</b>\n\nTap 🗑 to delete a category."

    await callback.message.edit_text(
        text, reply_markup=category_list_keyboard(categories, category_type)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("catdel:"))
async def delete_category(
    callback: CallbackQuery, category_service: CategoryService
) -> None:
    """
    Delete the selected category and refresh the list view.

    Transactions referencing this category retain history (category_id
    becomes NULL via ON DELETE SET NULL).
    """
    if callback.data is None or callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    category_id = int(callback.data.split(":", maxsplit=1)[1])
    user_id = callback.from_user.id

    try:
        category = await category_service.get_category(category_id, user_id)
        category_type = category.type
        await category_service.delete_category(category_id, user_id)
    except CategoryNotFoundError:
        await callback.answer("⚠️ Category not found.", show_alert=True)
        return

    categories = await category_service.get_categories(user_id, category_type)
    type_label = "💰 Income" if category_type == "income" else "💸 Expense"

    if not categories:
        text = f"<b>{type_label} categories</b>\n\nYou don't have any yet."
    else:
        text = f"<b>{type_label} categories</b>\n\nTap 🗑 to delete a category."

    await callback.message.edit_text(
        text, reply_markup=category_list_keyboard(categories, category_type)
    )
    await callback.answer("🗑 Category deleted.")


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery) -> None:
    """Absorb taps on non-interactive label buttons (category name display)."""
    await callback.answer()


# ---------------------------------------------------------------------------
# CREATE CATEGORY (FSM: enter name)
# ---------------------------------------------------------------------------

@router.callback_query(F.data.startswith("catnew:"))
async def start_create_category(callback: CallbackQuery, state: FSMContext) -> None:
    """
    Begin the 'create category' flow by asking the user to type a name.

    Stores the chosen category type (income/expense) in FSM data.
    """
    if callback.data is None or callback.message is None:
        await callback.answer()
        return

    category_type = callback.data.split(":", maxsplit=1)[1]

    await state.update_data(category_type=category_type)
    await state.set_state(AddCategoryStates.waiting_for_name)

    type_label = "income" if category_type == "income" else "expense"
    await callback.message.edit_text(
        f"➕ <b>New {type_label} category</b>\n\n"
        f"Send the name for the new category (max 50 characters).",
    )
    await callback.answer()


@router.message(AddCategoryStates.waiting_for_name, F.text)
async def process_category_name(
    message: Message, state: FSMContext, category_service: CategoryService
) -> None:
    """
    Validate and create the new category, then return to the category list.

    On validation error (empty, too long, or duplicate name), re-prompts
    the user without leaving the FSM state.
    """
    if message.from_user is None:
        await state.clear()
        return

    data = await state.get_data()
    category_type: str = data["category_type"]
    user_id = message.from_user.id

    try:
        category = await category_service.create_category(
            user_id=user_id, name=message.text or "", category_type=category_type
        )
    except CategoryValidationError as exc:
        await message.answer(
            f"⚠️ {exc}\n\nPlease send a different name, or use /categories to cancel.",
            reply_markup=cancel_keyboard(),
        )
        return

    await state.clear()

    categories = await category_service.get_categories(user_id, category_type)
    type_label = "💰 Income" if category_type == "income" else "💸 Expense"

    await message.answer(
        f"✅ Category <b>{category.name}</b> created!\n\n"
        f"<b>{type_label} categories</b>",
        reply_markup=category_list_keyboard(categories, category_type),
    )


@router.message(AddCategoryStates.waiting_for_name)
async def process_category_name_invalid_type(message: Message) -> None:
    """Handle non-text input during category name entry."""
    await message.answer(
        "⚠️ Please send the category name as text, or use /categories to cancel.",
    )
