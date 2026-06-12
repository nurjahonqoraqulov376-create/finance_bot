"""
keyboards/inline.py

All InlineKeyboardMarkup builders used across the bot. Centralizing
keyboard construction here keeps handlers focused on flow control and
ensures consistent callback_data formats throughout the project.

CALLBACK DATA CONVENTIONS:
    "cancel"                          -> cancel the current FSM flow
    "txtype:income" / "txtype:expense" -> transaction type selection in /add
    "txcat:<category_id>"            -> category selection in /add
    "catlist:income" / "catlist:expense" -> view categories of a type
    "catnew:income" / "catnew:expense"   -> start "create category" flow
    "catdel:<category_id>"           -> delete a category
    "catback"                         -> go back to the categories root menu
    "limitcat:<category_id>"         -> select category for /limit
"""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services.category_service import CategoryDTO


# ---------------------------------------------------------------------------
# GENERIC
# ---------------------------------------------------------------------------

def cancel_keyboard() -> InlineKeyboardMarkup:
    """
    Build a keyboard with a single 'Cancel' button.

    Used at every step of the /add FSM flow so the user can always
    abort the operation.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Cancel", callback_data="cancel")]
        ]
    )


# ---------------------------------------------------------------------------
# TRANSACTION ADD FLOW
# ---------------------------------------------------------------------------

def transaction_type_keyboard() -> InlineKeyboardMarkup:
    """
    Build the keyboard for choosing transaction type: Income or Expense.

    Used in Step 2 of the /add flow.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💰 Income", callback_data="txtype:income"),
                InlineKeyboardButton(text="💸 Expense", callback_data="txtype:expense"),
            ],
            [InlineKeyboardButton(text="❌ Cancel", callback_data="cancel")],
        ]
    )


def category_selection_keyboard(categories: list[CategoryDTO]) -> InlineKeyboardMarkup:
    """
    Build the keyboard for choosing a category during the /add flow.

    Args:
        categories: The list of categories matching the chosen transaction
                     type, to display as buttons (one per row for clarity).

    Returns:
        InlineKeyboardMarkup with one button per category plus Cancel.
        If the list is empty, only the Cancel button is shown.
    """
    rows: list[list[InlineKeyboardButton]] = []

    for category in categories:
        rows.append([
            InlineKeyboardButton(
                text=category.name,
                callback_data=f"txcat:{category.id}",
            )
        ])

    rows.append([InlineKeyboardButton(text="❌ Cancel", callback_data="cancel")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


# ---------------------------------------------------------------------------
# CATEGORIES CRUD MENU
# ---------------------------------------------------------------------------

def categories_root_keyboard() -> InlineKeyboardMarkup:
    """
    Build the root menu for /categories: choose income or expense list,
    or create a new category of either type.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💰 Income categories", callback_data="catlist:income"),
                InlineKeyboardButton(text="💸 Expense categories", callback_data="catlist:expense"),
            ],
            [
                InlineKeyboardButton(text="➕ New income category", callback_data="catnew:income"),
                InlineKeyboardButton(text="➕ New expense category", callback_data="catnew:expense"),
            ],
            [InlineKeyboardButton(text="❌ Close", callback_data="cancel")],
        ]
    )


def category_list_keyboard(categories: list[CategoryDTO], category_type: str) -> InlineKeyboardMarkup:
    """
    Build a keyboard listing categories of a given type, each with a
    delete button, plus navigation back to the root menu.

    Args:
        categories: Categories to display.
        category_type: 'income' or 'expense' (used for the "add new" button).

    Returns:
        InlineKeyboardMarkup with one row per category showing its name
        and a delete (🗑) action, plus "add new" and "back" controls.
    """
    rows: list[list[InlineKeyboardButton]] = []

    for category in categories:
        rows.append([
            InlineKeyboardButton(text=category.name, callback_data="noop"),
            InlineKeyboardButton(text="🗑 Delete", callback_data=f"catdel:{category.id}"),
        ])

    rows.append([
        InlineKeyboardButton(text="➕ New category", callback_data=f"catnew:{category_type}")
    ])
    rows.append([
        InlineKeyboardButton(text="⬅️ Back", callback_data="catback")
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_categories_keyboard() -> InlineKeyboardMarkup:
    """Build a simple keyboard with only a 'Back to categories' button."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Back to categories", callback_data="catback")]
        ]
    )


# ---------------------------------------------------------------------------
# LIMITS
# ---------------------------------------------------------------------------

def limit_category_keyboard(categories: list[CategoryDTO]) -> InlineKeyboardMarkup:
    """
    Build the keyboard for choosing an expense category to set a limit on.

    Args:
        categories: List of the user's expense categories.

    Returns:
        InlineKeyboardMarkup with one button per category plus Cancel.
    """
    rows: list[list[InlineKeyboardButton]] = []

    for category in categories:
        rows.append([
            InlineKeyboardButton(
                text=category.name,
                callback_data=f"limitcat:{category.id}",
            )
        ])

    rows.append([InlineKeyboardButton(text="❌ Cancel", callback_data="cancel")])

    return InlineKeyboardMarkup(inline_keyboard=rows)
