# FinSight — Personal Finance Tracker

A private, local-first personal finance app built with **Python, Streamlit, Pandas, Plotly and SQLite**. Track income and expenses, set monthly budgets, save toward goals, and see where your money goes. All data stays in a local SQLite database.

## Features

- **Multi-user accounts:** each person's data is isolated, protected by scrypt-hashed passwords, login throttling and expiring sessions.
- **Dashboard:**
  - income, expenses, net cashflow and savings rate, with prior-period comparison
  - insight cards
  - cashflow, category, daily-spend and cumulative charts
- **Manual entry and editing:**
  - a quick **Add transaction** dialog on every page
  - a single-transaction edit form
  - an inline editable ledger that saves only changed rows
- **Budgets:**
  - monthly limits per category with progress bars and month navigation
  - a list of spending in categories that have no budget
- **Savings goals:** contributions and withdrawals, the monthly amount needed to reach each target date, and Completed/Overdue status.
- **CSV import/export:**
  - column mapping, validation preview and duplicate-safe re-imports
  - flexible amount formats and day-first/month-first dates
  - formula-safe exports
- **Currencies:** USD, INR, EUR, GBP and MAD (display labels only; no conversion).

## Quick start

Requires Python 3.12 (recommended).

```bash
git clone https://github.com/dounya-simki/Finance-Tracker.git
cd Finance-Tracker
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt        # or requirements-dev.txt to include pytest
streamlit run app.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501, then choose **Create account**. New accounts start empty. To explore with demo records, go to **Data → Sample data → Load sample data**.

## Project structure

```
app.py                     Streamlit entry point and pages
finance_app/
  analytics.py             KPIs, breakdowns, budgets, goal projections (Pandas)
  auth.py                  Password hashing, login throttling, sessions
  config.py                Categories, accounts, currencies, DB path
  csv_io.py                CSV import parsing/validation and export
  database.py              User-scoped repository for transactions, budgets, goals
  filters.py               Date presets and filter validation
  storage.py               SQLite schema, migration and backups
  seed.py                  Sample data generator
  admin.py                 Local admin CLI (backup, password reset, legacy assignment)
  ui/                      Charts, reusable components and CSS
tests/                     Pytest suite, including headless Streamlit UI tests
```

## Using the app

- **Add transaction (sidebar):** a quick-entry dialog available on every page. Pick an existing account or type a new account name.
- **Overview:** income, expenses, net cashflow and savings rate compared with the prior period. "This Month" and "Year to Date" compare with the same days of the previous month or year. Also shows average daily spend, recurring expenses, insight cards (savings health, top category, recurring share, budget status for the current month), cashflow and spending charts, expandable analysis, and recent transactions.
- **Transactions:** add records with a form, edit a single record in the **Edit a transaction** form, or edit cells in the ledger and save. Only changed rows are written. Select records for confirmed deletion.
- **Filters:** choose a period, transaction types, categories, accounts, search text, and recurring status, then click **Apply filters**. Changes remain pending until submitted. **Reset filters** restores all types and the last six months. Empty categories/accounts mean all; at least one transaction type is required. Custom dates are used only with Custom Range. Filters affect Overview, Transactions, and filtered exports.
- **Budgets:** monthly limits compared with all spending in the selected month, independent of dashboard filters. Use Previous/Next to change month. **Spending without a budget** lists categories with expenses but no limit; **Set budget** or **Edit** preselects the category in the limit form.
- **Savings Goals:** lifetime progress with contributions and withdrawals, plus the monthly amount needed to reach each target date and Completed/Overdue badges. These are progress records; they do not create ledger transactions. Withdrawals stop at zero. Create a goal with a new name, or change name, target, saved amount or date in **Edit a goal**.
- **Data:** CSV import with column mapping and validation preview, full-ledger export, optional sample data, and confirmed reset of your financial data.
- **My Account:** display name, currency preference, password change, and logout.

USD, INR, EUR, GBP, and Moroccan dirham (**MAD**) are supported. The currency preference changes entry and display labels, including charts and goals; it does **not** convert existing amounts. A workspace assumes all amounts use the chosen currency.

CSV uploads must be UTF-8, at most 5 MB and 50,000 rows. Use categories shown in the app that match the transaction type. Amounts may include currency symbols or codes ($, ₹, €, £, USD, INR, EUR, GBP, MAD, Rs), thousands separators, and negative forms such as `-12.50`, `(12.50)` or `12.50-`. ISO dates (`2026-12-04`) are always read correctly; for slash dates choose **Day first** or **Month first**. The app warns when dates such as `03/04/2026` are ambiguous. Invalid rows are previewed and skipped only after explicit confirmation. Reimporting the same file with the same mapping does not duplicate transactions, even after signing out. A financial-data reset clears this import history. Spreadsheet formula prefixes in exported text are escaped with a leading apostrophe.

## Preserve and claim existing records

The first run upgrades the existing database transactionally and first creates a timestamped `.backup` file next to it using SQLite's backup API. Existing transactions, budgets, goals, and preferences remain unassigned and invisible to web accounts. They are never assigned to the first person who signs up.

1. Restart any older running instance of the app with the updated code.
2. Register the designated owner through the login page. Keep that account empty and do not save profile preferences yet.
3. From a local terminal in this project, run:

```powershell
.\.venv\Scripts\python.exe -m finance_app.admin assign-legacy --email owner@example.com
```

Replace the example email with the registered owner's email. The command backs up the database and atomically assigns all unclaimed records. It refuses to merge into an account with existing financial data or preferences. Repeating it after assignment makes no further changes. Refresh the signed-in app to see the assigned data. Legacy currency symbols are upgraded to ISO codes.

The default database is `data/finance.db`. Set `FINSIGHT_DB_PATH` to use another location; all app and administrator commands respect that setting.

## Password recovery and backups

Passwords use salted scrypt hashes (`N=131072, r=8, p=1`), with 15–128 characters accepted. Login failures are tracked in SQLite: five failures for an email within 15 minutes cause a 15-minute cooldown. Sessions remain in server memory, expire after 30 minutes of inactivity or 12 hours total, and are checked at interactions and once per minute while the page is open. Reloading after the browser connection is lost may require signing in again. Password changes and administrator resets revoke existing sessions.

For local administrator recovery:

```powershell
.\.venv\Scripts\python.exe -m finance_app.admin reset-password --email owner@example.com
.\.venv\Scripts\python.exe -m finance_app.admin backup
```

The reset command prompts for the password without putting it in shell arguments or logs. Backups contain sensitive finances and password hashes; protect them with the same filesystem access controls as the database. Database contents are not encrypted at rest. Email verification, emailed password recovery, and MFA are not included.

To restore, stop all app processes, preserve the current database and any `-wal`/`-shm` files in a separate folder, then copy a selected `.backup` to the configured database path. Start the app again. Restoring a pre-upgrade backup runs the migration again and requires explicit owner assignment.

For remote hosting, use HTTPS through a properly configured reverse proxy, keep Streamlit XSRF/CORS protection enabled, restrict filesystem access, and persist the database on a local disk for a single app instance. Public hosting and email-service configuration are not part of this local implementation. Never serve the project or database directory as static files.

## Tests

```bash
python -m pytest -q
```

Tests cover analytics, financial CRUD and atomic edits, two-user isolation, password hashing and throttling, session expiry/revocation, safe CSV handling, migration backup/rollback/assignment, and headless Streamlit page and account flows. For environments restricting the system temporary directory, pass a fresh workspace path such as `--basetemp=.cache/test-run-1`.
