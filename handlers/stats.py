"""
handlers/stats.py

Handles:
    /stats   - current month income/expense/net balance summary
    /report  - CSV export of current month transactions
    /monthly - 3-month income vs expense comparison
    /limit   - FSM flow to set a monthly spending limit on an expense category
"""

import logging
from datetime import datetime
from decimal import Decimal

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from handlers.states import SetLimitStates
from keyboards.inline import cancel_keyboard, limit_category_keyboard
from services.category_service import CategoryService
from services.transaction_service import (
    TransactionService,
    TransactionValidationError,
)

logger = logging.getLogger(__name__)

router = Router(name="stats")


# ---------------------------------------------------------------------------
# /stats
# ---------------------------------------------------------------------------

def _format_money(value: Decimal) -> str:
    """
    Format a Decimal amount with thousands separators and 2 decimals.

    Example: Decimal('1234.5') -> '1,234.50'
    """
    return f"{value:,.2f}"


@router.message(Command("stats"))
async def cmd_stats(message: Message, transaction_service: TransactionService) -> None:
    """Display the current month's income, expenses, and net balance."""
    if message.from_user is None:
        return

    user_id = message.from_user.id
    summary = await transaction_service.get_monthly_summary(user_id)

    net = summary.net_balance
    net_emoji = "🟢" if net >= 0 else "🔴"
    month_label = datetime.now().strftime("%B %Y")

    text = (
        f"<b>📊 Statistics for {month_label}</b>\n\n"
        f"💰 Income:   <b>{_format_money(summary.total_income)}</b>\n"
        f"💸 Expenses: <b>{_format_money(summary.total_expense)}</b>\n"
        f"{net_emoji} Net balance: <b>{_format_money(net)}</b>"
    )

    await message.answer(text)


# ---------------------------------------------------------------------------
# /report
# ---------------------------------------------------------------------------

@router.message(Command("report"))
async def cmd_report(message: Message, transaction_service: TransactionService) -> None:
    """
    Generate and send a CSV file containing the current month's
    transactions.
    """
    if message.from_user is None:
        return

    user_id = message.from_user.id
    csv_buffer = await transaction_service.generate_monthly_csv_report(user_id)

    month_label = datetime.now().strftime("%Y-%m")
    filename = f"report_{month_label}.csv"

    document = BufferedInputFile(csv_buffer.read(), filename=filename)

    await message.answer_document(
        document=document,
        caption=f"📄 Your transaction report for {datetime.now().strftime('%B %Y')}.",
    )


# ---------------------------------------------------------------------------
# /monthly
# ---------------------------------------------------------------------------

@router.message(Command("monthly"))
async def cmd_monthly(message: Message, transaction_service: TransactionService) -> None:
    """
    Display a comparison of income, expenses, and net balance for the
    last 3 months.
    """
    if message.from_user is None:
        return

    user_id = message.from_user.id
    comparison = await transaction_service.get_monthly_comparison(user_id)

    if not comparison:
        await message.answer(
            "📭 No transaction data available yet for the last 3 months.\n\n"
            "Use /add to start tracking your finances!"
        )
        return

    lines = ["<b>📈 3-month comparison</b>\n"]

    for item in comparison:
        month_label = item.month.strftime("%B %Y")
        net = item.net_balance
        net_emoji = "🟢" if net >= 0 else "🔴"

        lines.append(
            f"<b>{month_label}</b>\n"
            f"  💰 Income:   {_format_money(item.total_income)}\n"
            f"  💸 Expenses: {_format_money(item.total_expense)}\n"
            f"  {net_emoji} Net: {_format_money(net)}"
        )

    await message.answer("\n\n".join(lines))


# ---------------------------------------------------------------------------
# /limit (FSM: select category -> enter amount)
# ---------------------------------------------------------------------------

@router.message(Command("limit"))
async def cmd_limit(
    message: Message, state: FSMContext, category_service: CategoryService
) -> None:
    """
    Start the /limit flow: show the user's expense categories so they
    can choose which one to set a monthly limit on.
    """
    if message.from_user is None:
        return

    await state.clear()
    user_id = message.from_user.id

    categories = await category_service.get_categories(user_id, "expense")

    if not categories:
        await message.answer(
            "⚠️ You don't have any expense categories yet.\n\n"
            "Create one first using /categories, then run /limit again."
        )
        return

    await state.set_state(SetLimitStates.waiting_for_category)

    await message.answer(
        "💸 <b>Set a monthly spending limit</b>\n\n"
        "Choose the expense category:",
        reply_markup=limit_category_keyboard(categories),
    )


@router.callback_query(SetLimitStates.waiting_for_category, F.data.startswith("limitcat:"))
async def process_limit_category(
    callback: CallbackQuery, state: FSMContext, category_service: CategoryService
) -> None:
    """
    Handle category selection for /limit and prompt for the limit amount.
    """
    if callback.data is None or callback.message is None or callback.from_user is None:
        await callback.answer()
        return

    category_id = int(callback.data.split(":", maxsplit=1)[1])
    user_id = callback.from_user.id

    try:
        category = await category_service.get_category(category_id, user_id)
    except Exception:
        await callback.answer("⚠️ Category not found. Please try /limit again.", show_alert=True)
        await state.clear()
        return

    await state.update_data(category_id=category.id, category_name=category.name)
    await state.set_state(SetLimitStates.waiting_for_amount)

    await callback.message.edit_text(
        f"✅ Category: <b>{category.name}</b>\n\n"
        f"💵 Enter the monthly spending limit amount (e.g. <code>500</code>):",
        reply_markup=cancel_keyboard(),
    )
    await callback.answer()


@router.message(SetLimitStates.waiting_for_amount, F.text)
async def process_limit_amount(
    message: Message,
    state: FSMContext,
    transaction_service: TransactionService,
) -> None:
    """
    Validate the limit amount, persist it, and confirm to the user.
    """
    if message.from_user is None:
        await state.clear()
        return

    try:
        # Reuse TransactionService.parse_amount for consistent validation
        # of positive monetary values.
        limit_amount = TransactionService.parse_amount(message.text or "")
    except TransactionValidationError as exc:
        await message.answer(
            f"⚠️ {exc}\n\nPlease try again, or press Cancel.",
            reply_markup=cancel_keyboard(),
        )
        return

    data = await state.get_data()
    category_id: int = data["category_id"]
    category_name: str = data["category_name"]
    user_id = message.from_user.id

    await transaction_service.set_category_limit(user_id, category_id, limit_amount)
    await state.clear()

    await message.answer(
        f"✅ Monthly limit for <b>{category_name}</b> set to "
        f"<b>{_format_money(limit_amount)}</b>.\n\n"
        f"You'll be notified if your spending in this category exceeds this limit."
    )


@router.message(SetLimitStates.waiting_for_amount)
async def process_limit_amount_invalid_type(message: Message) -> None:
    """Handle non-text input during the limit amount step."""
    await message.answer(
        "⚠️ Please send the limit amount as text (a number).",
        reply_markup=cancel_keyboard(),
    )
