"""
handlers/states.py

FSM state group definitions shared across handlers. Kept in a separate
module to avoid circular imports between handlers/transactions.py,
handlers/categories.py, and handlers/stats.py (e.g. /limit flow lives
in stats.py but reuses category selection patterns).
"""

from aiogram.fsm.state import State, StatesGroup


class AddTransactionStates(StatesGroup):
    """States for the /add transaction FSM flow."""
    waiting_for_amount = State()
    waiting_for_type = State()
    waiting_for_category = State()
    waiting_for_note = State()


class AddCategoryStates(StatesGroup):
    """States for the 'create category' FSM flow within /categories."""
    waiting_for_name = State()


class SetLimitStates(StatesGroup):
    """States for the /limit FSM flow."""
    waiting_for_category = State()
    waiting_for_amount = State()
