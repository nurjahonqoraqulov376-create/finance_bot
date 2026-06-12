"""
handlers package

Contains all aiogram Router definitions, organized by feature:
    - start.py        -> /start registration
    - transactions.py -> /add (FSM), /history
    - stats.py        -> /stats, /report, /monthly, /limit (FSM)
    - categories.py   -> /categories CRUD

Each router is registered onto the Dispatcher in bot.py.
"""
