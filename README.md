# Telegram Personal Finance Tracker Bot

A production-ready Telegram bot for tracking personal income and expenses,
built with Python 3.12+, Aiogram 3.x, PostgreSQL, and asyncpg.

## Project tree

```
finance_bot/
├── .env                  # Your real secrets (gitignored)
├── .env.example          # Template for required environment variables
├── .gitignore
├── requirements.txt
├── bot.py                # Entry point: logging, DB pool, DI, polling
├── config.py             # Loads and validates env vars
├── schema.sql            # Standalone PostgreSQL schema
├── finance_bot.service   # systemd unit file
├── db/
│   ├── __init__.py
│   ├── connection.py     # asyncpg pool + schema init
│   └── queries.py         # All raw SQL queries
├── services/
│   ├── user_service.py
│   ├── transaction_service.py
│   └── category_service.py
├── handlers/
│   ├── __init__.py
│   ├── states.py          # FSM state groups
│   ├── start.py            # /start
│   ├── transactions.py     # /add (FSM), /history
│   ├── stats.py            # /stats, /report, /monthly, /limit (FSM)
│   └── categories.py       # /categories CRUD
└── keyboards/
    └── inline.py            # All InlineKeyboardMarkup builders
```

## Commands

| Command | Description |
|---|---|
| `/start` | Register your account |
| `/add` | Add an income/expense transaction (FSM: amount → type → category → note) |
| `/stats` | Current month income, expenses, net balance |
| `/history` | Last 10 transactions |
| `/categories` | CRUD for your categories |
| `/report` | Download current month's transactions as CSV |
| `/limit` | Set a monthly spending limit per expense category |
| `/monthly` | Compare income/expenses for the last 3 months |

---

## 1. PostgreSQL setup

```bash
sudo -u postgres psql

CREATE DATABASE finance_bot;
CREATE USER finance_bot_user WITH ENCRYPTED PASSWORD 'change_this_password';
GRANT ALL PRIVILEGES ON DATABASE finance_bot TO finance_bot_user;
\c finance_bot
GRANT ALL ON SCHEMA public TO finance_bot_user;
\q
```

The bot automatically creates all tables on startup (`init_schema()`), but
you can also run `schema.sql` manually:

```bash
psql -U finance_bot_user -d finance_bot -f schema.sql
```

---

## 2. Local setup

```bash
git clone <your-repo-url> finance_bot
cd finance_bot

python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: set BOT_TOKEN (from @BotFather) and DB_* values

python bot.py
```

---

## 3. VPS deployment guide (Ubuntu/Debian)

```bash
# 1. Update system and install prerequisites
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3.12 python3.12-venv python3-pip postgresql postgresql-contrib git

# 2. Create a dedicated user
sudo useradd -m -s /bin/bash botuser
sudo su - botuser

# 3. Clone and set up the project
git clone <your-repo-url> /opt/finance_bot
cd /opt/finance_bot
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
nano .env   # fill in BOT_TOKEN and DB_* credentials

# 5. Set up PostgreSQL (run as postgres superuser, see section 1)

# 6. Test run
python bot.py
# Press Ctrl+C once you confirm it connects and polls successfully
```

---

## 4. Running with systemd (recommended for production)

```bash
sudo cp finance_bot.service /etc/systemd/system/finance_bot.service
sudo nano /etc/systemd/system/finance_bot.service
# Adjust User, Group, WorkingDirectory, ExecStart paths if needed

sudo systemctl daemon-reload
sudo systemctl enable finance_bot
sudo systemctl start finance_bot

# Check status and logs
sudo systemctl status finance_bot
sudo journalctl -u finance_bot -f
```

To restart after code changes:

```bash
sudo systemctl restart finance_bot
```

---

## 5. Running with `screen` (quick alternative to systemd)

```bash
sudo apt install -y screen

screen -S financebot
cd /opt/finance_bot
source venv/bin/activate
python bot.py

# Detach: Ctrl+A then D
# Reattach later:
screen -r financebot

# List sessions:
screen -ls

# Kill session:
screen -X -S financebot quit
```

---

## 6. Railway deployment guide

1. Push this project to a GitHub repository.
2. Go to https://railway.app and create a **New Project** → **Deploy from GitHub repo**.
3. Add a **PostgreSQL** plugin to the project (Railway provisions `DATABASE_URL`
   and individual `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` variables).
4. In your service's **Variables** tab, set:
   - `BOT_TOKEN` = your Telegram bot token
   - `DB_HOST` = value of `PGHOST`
   - `DB_PORT` = value of `PGPORT`
   - `DB_NAME` = value of `PGDATABASE`
   - `DB_USER` = value of `PGUSER`
   - `DB_PASS` = value of `PGPASSWORD`
5. Set the **Start Command** to:
   ```
   python bot.py
   ```
6. Deploy. Railway will install `requirements.txt` automatically (Nixpacks
   auto-detects Python projects). Check the **Deploy Logs** to confirm
   "Bot is now polling for updates...".

---

## 7. Render deployment guide

1. Push this project to a GitHub repository.
2. On https://render.com, create a **New PostgreSQL** instance (note the
   connection details shown after creation).
3. Create a **New Background Worker** (not a Web Service, since this bot
   uses long polling and exposes no HTTP port).
4. Connect your GitHub repo.
5. Set:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python bot.py`
6. Under **Environment**, add:
   - `BOT_TOKEN`
   - `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`
     (from the PostgreSQL instance's connection info — use the **internal**
     hostname for lower latency if the worker and DB are in the same region)
7. Deploy. Check the logs for "Bot is now polling for updates...".

---

## 8. Testing instructions

1. Open your bot in Telegram and send `/start` — you should receive a
   welcome message and be registered.
2. Send `/categories` → create at least one **income** and one **expense**
   category.
3. Send `/add`:
   - Enter an amount (e.g. `100`)
   - Choose Income or Expense
   - Choose a category
   - Enter a note or `-` to skip
   - Confirm you receive a "Transaction saved!" message.
4. Send `/stats` — verify totals reflect the transaction you just added.
5. Send `/history` — verify the transaction appears with correct date,
   category, amount, and note.
6. Send `/report` — verify a `.csv` file is sent and contains the transaction.
7. Send `/limit` — choose an expense category and set a small limit (e.g. `50`).
   Then `/add` an expense in that category exceeding the limit — verify
   you receive a budget alert.
8. Send `/monthly` — verify it shows up to 3 months of income/expense totals.
9. Test the **Cancel** button at any step of `/add` or `/limit` — verify
   the FSM resets cleanly (you can immediately start a new `/add`).
10. Test error handling: temporarily stop PostgreSQL and send a command —
    verify the bot logs the error and replies with a graceful error message
    instead of crashing.

---

## 9. Production checklist

- [ ] `.env` is populated with real `BOT_TOKEN` and DB credentials, and is **not** committed to git
- [ ] PostgreSQL user has the minimum necessary privileges (no superuser)
- [ ] PostgreSQL is configured to accept connections only from the bot's host (firewall / `pg_hba.conf`)
- [ ] `schema.sql` applied or `init_schema()` confirmed to run successfully on first start
- [ ] Bot is running under systemd (or equivalent) with `Restart=on-failure`
- [ ] Logs are being written to `bot.log` and rotating correctly (check after a few days)
- [ ] `bot.delete_webhook(drop_pending_updates=True)` confirmed in logs on startup (prevents stale update backlog)
- [ ] Verified all 7 commands (`/start`, `/add`, `/stats`, `/history`, `/categories`, `/report`, `/limit`, `/monthly`) work end-to-end
- [ ] Tested Cancel button on every FSM flow
- [ ] Tested behavior when database is temporarily unreachable
- [ ] Confirmed no secrets appear in logs
- [ ] Set up monitoring/alerting on the systemd service (e.g. `systemctl status`, uptime checks)
- [ ] Regular PostgreSQL backups configured (`pg_dump` cron job or managed backup service)
