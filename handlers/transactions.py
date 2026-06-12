"""
handlers/transactions.py

Handles the /add FSM flow (amount -> type -> category -> note -> save)
and the /history command. Handlers here only receive updates, validate
raw input format, and call into TransactionService / CategoryService.
All business rules (amount parsing, note validation, persistence,
limit checking) live in the service layer.
"""

import logging
from decimal import Decimal

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from handlers.states import AddTransactionStates
from keyboards.inline import (
    cancel_keyboard,
    category_selection_keyboard,
    transaction_type_keyboard,
)
from services.category_service import CategoryService
from services.transaction_service import (
    TransactionService,
    TransactionValidationError,
)

logger = logging.getLogger(__name__)

router = Router(name="transactions")


# ---------------------------------------------------------------------------
# /add FLOW -- STEP 1: AMOUNT
# ---------------------------------------------------------------------------

@router.message(Command("add"))
async def cmd_add(message: Message, state: FSMContext) -> None:
    """
    Start the /add transaction flow.

    Clears any previous FSM state and prompts the user for an amount.
    """
    await state.clear()
    await state.set_state(AddTransactionStates.waiting_for_amount)

    await message.answer(
        "💵 <b>Step 1/4: Enter the amount</b>\n\n"
        "Send a positive number, e.g. <code>150</code> or <code>99.50</code>.",
        reply_markup=cancel_keyboard(),
    )


@router.message(AddTransactionStates.waiting_for_amount, F.text)
async def process_amount(message: Message, state: FSMContext) -> None:
    """
    Validate the amount entered by the user and move to type selection.

    On validation failure, re-prompts the user without advancing state.
    """
    try:
        amount = TransactionService.parse_amount(message.text or "")
    except TransactionValidationError as exc:
        await message.answer(
            f"⚠️ {exc}\n\nPlease try again, or press Cancel.",
            reply_markup=cancel_keyboard(),
        )
        return

    # Store the validated amount as a string (Decimal is not JSON-serializable
    # by default in some FSM storage backends, so we store the canonical string).
    await state.update_data(amount=str(amount))
    await state.set_state(AddTransactionStates.waiting_for_type)

    await message.answer(
        f"✅ Amount: <b>{amount}</b>\n\n"
        f"💼 <b>Step 2/4: Select transaction type</b>",
        reply_markup=transaction_type_keyboard(),
    )


@router.message(AddTransactionStates.waiting_for_amount)
async def process_amount_invalid_type(message: Message) -> None:
    """Handle non-text input (e.g. stickers/photos) during the amount step."""
    await message.answer(
        "⚠️ Please send the amount as text (a number).",
        reply_markup=cancel_keyboard(),
    )


# ---------------------------------------------------------------------------
# /add FLOW -- STEP 2: TRANSACTION TYPE
# ---------------------------------------------------------------------------

@router.callback_query(AddTransactionStates.waiting_for_type, F.data.startswith("txtype:"))
async def process_type(
    callback: CallbackQuery, state: FSMContext, category_service: CategoryService
) -> None:
    """
    Handle transaction type selection (income/expense) and present
    the user's categories of that type for Step 3.

    If the user has no categories of the chosen type, instructs them
    to create one first via /categories and cancels the flow.
    """
    if callback.data is None or callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    transaction_type = callback.data.split(":", maxsplit=1)[1]
    user_id = callback.from_user.id

    categories = await category_service.get_categories(user_id, transaction_type)

    if not categories:
        await callback.message.edit_text(
            f"⚠️ You don't have any {transaction_type} categories yet.\n\n"
            f"Please create one first using /categories, then run /add again."
        )
        await state.clear()
        await callback.answer()
        return

    await state.update_data(transaction_type=transaction_type)
    await state.set_state(AddTransactionStates.waiting_for_category)

    type_label = "💰 Income" if transaction_type == "income" else "💸 Expense"
    await callback.message.edit_text(
        f"✅ Type: <b>{type_label}</b>\n\n"
        f"📂 <b>Step 3/4: Select a category</b>",
        reply_markup=category_selection_keyboard(categories),
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# /add FLOW -- STEP 3: CATEGORY
# ---------------------------------------------------------------------------

@router.callback_query(AddTransactionStates.waiting_for_category, F.data.startswith("txcat:"))
async def process_category(
    callback: CallbackQuery, state: FSMContext, category_service: CategoryService
) -> None:
    """
    Handle category selection and move to the note step.

    Validates that the selected category exists and belongs to the user
    (defensive check in case of stale keyboards).
    """
    if callback.data is None or callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    category_id = int(callback.data.split(":", maxsplit=1)[1])
    user_id = callback.from_user.id

    try:
        category = await category_service.get_category(category_id, user_id)
    except Exception:
        await callback.answer("⚠️ This category no longer exists. Please start over with /add.", show_alert=True)
        await state.clear()
        return

    await state.update_data(category_id=category.id, category_name=category.name)
    await state.set_state(AddTransactionStates.waiting_for_note)

    await callback.message.edit_text(
        f"✅ Category: <b>{category.name}</b>\n\n"
        f"📝 <b>Step 4/4: Enter a note</b>\n\n"
        f"Send a short description, or send <code>-</code> to skip.",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


# ---------------------------------------------------------------------------
# /add FLOW -- STEP 4: NOTE + SAVE
# ---------------------------------------------------------------------------

@router.message(AddTransactionStates.waiting_for_note, F.text)
async def process_note(
    message: Message,
    state: FSMContext,
    transaction_service: TransactionService,
) -> None:
    """
    Validate the note, save the transaction, and check category limits.

    On success, confirms the saved transaction and -- if a monthly limit
    is configured for an expense category and it has been exceeded --
    sends a warning notification.
    """
    if message.from_user is None:
        await state.clear()
        return

    try:
        note = TransactionService.validate_note(message.text or "")
    except TransactionValidationError as exc:
        await message.answer(
            f"⚠️ {exc}\n\nPlease try again, or press Cancel.",
            reply_markup=cancel_keyboard(),
        )
        return

    data = await state.get_data()
    user_id = message.from_user.id

    amount = Decimal(data["amount"])
    category_id: int = data["category_id"]
    category_name: str = data["category_name"]
    transaction_type: str = data["transaction_type"]

    transaction = await transaction_service.add_transaction(
        user_id=user_id,
        category_id=category_id,
        amount=amount,
        note=note,
    )

    type_emoji = "💰" if transaction_type == "income" else "💸"
    note_display = note if note else "<i>no note</i>"

    confirmation = (
        f"✅ <b>Transaction saved!</b>\n\n"
        f"{type_emoji} {transaction_type.capitalize()}: <b>{transaction.amount}</b>\n"
        f"📂 Category: {category_name}\n"
        f"📝 Note: {note_display}\n"
        f"🕒 {transaction.created_at.strftime('%Y-%m-%d %H:%M')}"
    )
    await message.answer(confirmation)

    # Check spending limit only for expense transactions.
    if transaction_type == "expense":
        limit_result = await transaction_service.check_category_limit(
            user_id=user_id, category_id=category_id, category_name=category_name
        )
        if limit_result is not None and limit_result.exceeded:
            await message.answer(
                f"⚠️ <b>Budget alert!</b>\n\n"
                f"You've exceeded your monthly limit for "
                f"<b>{limit_result.category_name}</b>.\n\n"
                f"Limit: {limit_result.limit}\n"
                f"Spent this month: {limit_result.spent}\n"
                f"Over by: {limit_result.spent - limit_result.limit}"
            )

    await state.clear()


@router.message(AddTransactionStates.waiting_for_note)
async def process_note_invalid_type(message: Message) -> None:
    """Handle non-text input during the note step."""
    await message.answer(
        "⚠️ Please send the note as text, or send <code>-</code> to skip.",
        reply_markup=cancel_keyboard(),
    )


# ---------------------------------------------------------------------------
# /history
# ---------------------------------------------------------------------------

@router.message(Command("history"))
async def cmd_history(message: Message, transaction_service: TransactionService) -> None:
    """
    Display the user's last 10 transactions with date, category,
    amount, and note, formatted as a readable list.
    """
    if message.from_user is None:
        return

    user_id = message.from_user.id
    transactions = await transaction_service.get_recent_transactions(user_id)

    if not transactions:
        await message.answer(
            "📭 You don't have any transactions yet.\n\nUse /add to record your first one!"
        )
        return

    lines = ["<b>🧾 Last 10 transactions</b>\n"]

    for tx in transactions:
        if tx.category_type == "income":
            emoji = "💰"
            sign = "+"
        elif tx.category_type == "expense":
            emoji = "💸"
            sign = "-"
        else:
            emoji = "❔"
            sign = ""

        category_label = tx.category_name or "Uncategorized"
        note_label = f" — {tx.note}" if tx.note else ""
        date_label = tx.created_at.strftime("%d %b, %H:%M")

        lines.append(
            f"{emoji} <b>{sign}{tx.amount}</b> | {category_label}{note_label}\n"
            f"    🕒 {date_label}"
        )

    await message.answer("\n\n".join(lines))


# ---------------------------------------------------------------------------
# CANCEL HANDLER (shared across FSM flows in this router)
# ---------------------------------------------------------------------------

@router.callback_query(F.data == "cancel")
async def process_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    """
    Handle the 'Cancel' button at any step of any FSM flow.

    Clears the FSM state and informs the user the operation was cancelled.
    """
    await state.clear()

    if callback.message is not None:
        await callback.message.edit_text("❌ Operation cancelled.")

    await callback.answer()
