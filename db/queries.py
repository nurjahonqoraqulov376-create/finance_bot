"""
db/queries.py

Centralized storage for all raw SQL query strings used in the application.

Keeping queries here (rather than scattered inline in services) makes it
easy to audit for SQL injection risks, review query plans, and reuse
queries across services. All queries use $1, $2, ... placeholders for
asyncpg parameter binding -- never string interpolation.
"""

# ---------------------------------------------------------------------------
# USERS
# ---------------------------------------------------------------------------

GET_USER_BY_ID = """
SELECT id, name, created_at
FROM users
WHERE id = $1;
"""

CREATE_USER = """
INSERT INTO users (id, name)
VALUES ($1, $2)
ON CONFLICT (id) DO NOTHING
RETURNING id, name, created_at;
"""

# ---------------------------------------------------------------------------
# CATEGORIES
# ---------------------------------------------------------------------------

GET_CATEGORIES_BY_USER_AND_TYPE = """
SELECT id, user_id, name, type
FROM categories
WHERE user_id = $1 AND type = $2
ORDER BY name ASC;
"""

GET_ALL_CATEGORIES_BY_USER = """
SELECT id, user_id, name, type
FROM categories
WHERE user_id = $1
ORDER BY type ASC, name ASC;
"""

GET_CATEGORY_BY_ID = """
SELECT id, user_id, name, type
FROM categories
WHERE id = $1 AND user_id = $2;
"""

CREATE_CATEGORY = """
INSERT INTO categories (user_id, name, type)
VALUES ($1, $2, $3)
RETURNING id, user_id, name, type;
"""

DELETE_CATEGORY = """
DELETE FROM categories
WHERE id = $1 AND user_id = $2;
"""

CHECK_CATEGORY_NAME_EXISTS = """
SELECT EXISTS(
    SELECT 1 FROM categories
    WHERE user_id = $1 AND LOWER(name) = LOWER($2) AND type = $3
);
"""

# ---------------------------------------------------------------------------
# TRANSACTIONS
# ---------------------------------------------------------------------------

CREATE_TRANSACTION = """
INSERT INTO transactions (user_id, category_id, amount, note)
VALUES ($1, $2, $3, $4)
RETURNING id, user_id, category_id, amount, note, created_at;
"""

GET_RECENT_TRANSACTIONS = """
SELECT
    t.id,
    t.amount,
    t.note,
    t.created_at,
    c.name AS category_name,
    c.type AS category_type
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.user_id = $1
ORDER BY t.created_at DESC
LIMIT $2;
"""

GET_MONTHLY_SUMMARY = """
SELECT
    COALESCE(SUM(CASE WHEN c.type = 'income' THEN t.amount ELSE 0 END), 0) AS total_income,
    COALESCE(SUM(CASE WHEN c.type = 'expense' THEN t.amount ELSE 0 END), 0) AS total_expense
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.user_id = $1
  AND date_trunc('month', t.created_at) = date_trunc('month', CURRENT_DATE);
"""

GET_MONTHLY_TRANSACTIONS_FOR_EXPORT = """
SELECT
    t.created_at,
    c.name AS category_name,
    c.type AS category_type,
    t.amount,
    t.note
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.user_id = $1
  AND date_trunc('month', t.created_at) = date_trunc('month', CURRENT_DATE)
ORDER BY t.created_at ASC;
"""

GET_CATEGORY_SPENT_THIS_MONTH = """
SELECT COALESCE(SUM(t.amount), 0) AS spent
FROM transactions t
WHERE t.user_id = $1
  AND t.category_id = $2
  AND date_trunc('month', t.created_at) = date_trunc('month', CURRENT_DATE);
"""

GET_MONTHLY_COMPARISON = """
SELECT
    date_trunc('month', t.created_at) AS month,
    COALESCE(SUM(CASE WHEN c.type = 'income' THEN t.amount ELSE 0 END), 0) AS total_income,
    COALESCE(SUM(CASE WHEN c.type = 'expense' THEN t.amount ELSE 0 END), 0) AS total_expense
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
WHERE t.user_id = $1
  AND t.created_at >= date_trunc('month', CURRENT_DATE) - INTERVAL '1 month' * $2
GROUP BY date_trunc('month', t.created_at)
ORDER BY month DESC;
"""

# ---------------------------------------------------------------------------
# CATEGORY LIMITS
# ---------------------------------------------------------------------------

UPSERT_CATEGORY_LIMIT = """
INSERT INTO category_limits (user_id, category_id, monthly_limit)
VALUES ($1, $2, $3)
ON CONFLICT (user_id, category_id)
DO UPDATE SET monthly_limit = EXCLUDED.monthly_limit
RETURNING id, user_id, category_id, monthly_limit;
"""

GET_CATEGORY_LIMIT = """
SELECT monthly_limit
FROM category_limits
WHERE user_id = $1 AND category_id = $2;
"""

GET_ALL_LIMITS_FOR_USER = """
SELECT
    cl.category_id,
    c.name AS category_name,
    cl.monthly_limit
FROM category_limits cl
JOIN categories c ON c.id = cl.category_id
WHERE cl.user_id = $1
ORDER BY c.name ASC;
"""
