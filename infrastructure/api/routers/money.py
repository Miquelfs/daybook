"""
Money / Finance API router.
All analytics are pure SQL — no pandas dependency.
"""

import calendar
import csv as _csv
import io
import sqlite3
import uuid
from datetime import date, datetime
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from infrastructure.api.db_money import get_money_db
from domains.money import budgets, income as income_projection, invested
from infrastructure.api.models.money import (
    AccountBalance, AccountCreate, AccountInfo, AccountPatch,
    TransferHoldingsBody, TransferHoldingsResult,
    AllocationSlice, AnomalyReport, BudgetAlert,
    CategoryBudget, CategoryMeta, CategoryMonthSpend, CategorySpikeAnomaly, CategoryStats, CategoryTrendsData, SubcategoryBreakdown,
    DaySpend, EfficiencyData, EfficiencyRow, ForecastData, HistoricalData,
    MonthlyAnomaly, MonthlyAnomalyReport, MonthlySeriesPoint,
    SeasonalData, SeasonalMonth, WaterfallData, WaterfallItem,
    HoldingCreate, HoldingHistoryPoint, HoldingOut, HoldingPatch,
    InvestmentPlanCreate, InvestmentPlanOut, InvestmentPlanPatch,
    IsinCandidate, IsinLookupResult,
    LargeTxAnomaly, ManualValueBody, MerchantSuggestion, MoneyMeta,
    RealizedTradeOut,
    MonthDetail, MonthHistory, MonthOverview, MonthSummary,
    BuyHoldingBody, BuyResult,
    MoverOut, PlanExecutionOut, PlanRunResult,
    SellHoldingBody, SellResult,
    PortfolioHistoryPoint, PortfolioOverview, PortfolioSummary,
    SavingsStreak, SpendingPatterns, TrendsData,
    TransactionCreate, TransactionOut, TransactionPatch,
    WeekSpend,
)
from domains.money.money_config import (
    CATEGORY_EMOJI, EXPENSE_CATEGORIES, classify,
    FIXED_RECURRING_CATEGORIES,
    INCOME_CATEGORIES, LIQUID_ACCOUNTS, INVESTMENT_ACCOUNTS,
    ACCOUNT_TYPES, INVESTMENT_TYPES, LIQUID_TYPES,
)

router = APIRouter(prefix="/money", tags=["money"])

DB = Annotated[sqlite3.Connection, Depends(get_money_db)]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _account_types(conn: sqlite3.Connection) -> dict[str, str]:
    """Resolve every account name to its type.

    The user-managed `accounts` table wins; the hardcoded config dicts are the
    fallback for any legacy account not yet in the table. Anything unresolved is
    "Unknown". This replaces the old hardcoded-only classification so accounts
    created from the UI are bucketed correctly.
    """
    types: dict[str, str] = {**LIQUID_ACCOUNTS, **INVESTMENT_ACCOUNTS}
    try:
        for r in conn.execute("SELECT name, account_type FROM accounts").fetchall():
            types[r["name"]] = r["account_type"]
    except sqlite3.OperationalError:
        pass  # accounts table not migrated yet — fall back to config dicts
    return types


def _is_investment_type(acct_type: str) -> bool:
    return acct_type in INVESTMENT_TYPES


def _investment_account_names(conn: sqlite3.Connection) -> set[str]:
    """Names of all accounts classified as investment (table + config)."""
    return {name for name, t in _account_types(conn).items() if _is_investment_type(t)}


def _row_to_txn(row: sqlite3.Row) -> TransactionOut:
    return TransactionOut(
        id=row["id"],
        source=row["source"],
        date=row["date"],
        name=row["name"],
        amount=row["amount"],
        account=row["account"],
        category=row["category"],
        subcategory=row["subcategory"],
        transaction_type=row["transaction_type"],
        notes=row["notes"],
        created_at=row["created_at"],
        has_receipt=bool(row["has_receipt"]) if "has_receipt" in row.keys() else False,
        vehicle_id=row["vehicle_id"] if "vehicle_id" in row.keys() else None,
    )


def _days_in_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def _budget_status(spent: float, budget: float, velocity: float) -> str:
    if budget == 0:
        return "No Budget"
    if velocity > 1.2:
        return "Over Pace"
    if spent > budget:
        return "Over Budget"
    return "OK"


# ── Transactions ──────────────────────────────────────────────────────────────

@router.post("/transactions", response_model=TransactionOut)
def create_transaction(body: TransactionCreate, conn: DB):
    """Create a new locally-entered transaction."""
    txn_id = "local-" + str(uuid.uuid4())
    txn_type = classify(body.category)

    if txn_type == "Transfer" and body.to_account and body.to_account.strip():
        return _create_transfer_pair(conn, body)

    # Apply sign convention: Expense default negative, but "+" sign means reimbursement (positive)
    if txn_type == "Expense":
        stored_amount = abs(body.amount) if body.sign == "+" else -abs(body.amount)
    elif txn_type == "Income":
        stored_amount = abs(body.amount)
    else:
        # Transfer / Finance: apply sign explicitly (amount from UI is always positive)
        stored_amount = abs(body.amount) if body.sign == "+" else -abs(body.amount)

    conn.execute(
        """INSERT OR IGNORE INTO transactions
             (id, source, notion_id, date, name, amount, account, category,
              subcategory, transaction_type, notes, source_id, vehicle_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (txn_id, "local", None, body.date, body.name, stored_amount,
         body.account, body.category, body.subcategory, txn_type, body.notes,
         body.source_id, body.vehicle_id),
    )
    conn.commit()
    # If source_id already exists, IGNORE silently — return the existing row
    if body.source_id:
        existing = conn.execute(
            "SELECT * FROM transactions WHERE source_id=?", (body.source_id,)
        ).fetchone()
        if existing:
            return _row_to_txn(existing)
    row = conn.execute("SELECT * FROM transactions WHERE id=?", (txn_id,)).fetchone()
    return _row_to_txn(row)


TRANSFER_PREFIX = "transfer:"


def _create_transfer_pair(conn, body: TransactionCreate) -> TransactionOut:
    """One transfer, two rows: −amount on `account`, +amount on `to_account`. Returns the outgoing row."""
    src, dst = (body.account or "").strip(), body.to_account.strip()
    if not src or src == dst:
        raise HTTPException(status_code=422, detail="Pick two different accounts")
    pair = str(uuid.uuid4())
    out_id = "local-" + str(uuid.uuid4())
    for tid, acc, amt, leg in ((out_id, src, -abs(body.amount), "out"),
                               ("local-" + str(uuid.uuid4()), dst, abs(body.amount), "in")):
        conn.execute(
            """INSERT INTO transactions
                 (id, source, notion_id, date, name, amount, account, category,
                  subcategory, transaction_type, notes, source_id, vehicle_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (tid, "local", None, body.date, body.name, amt, acc, body.category, body.subcategory,
             "Transfer", body.notes, f"{TRANSFER_PREFIX}{pair}:{leg}", None))
    conn.commit()
    return _row_to_txn(conn.execute("SELECT * FROM transactions WHERE id=?", (out_id,)).fetchone())


def _transfer_twin(conn, row) -> Optional[str]:
    """The other leg of a transfer made in one go, if this row is one."""
    sid = row["source_id"] if "source_id" in row.keys() else None
    if not sid or not sid.startswith(TRANSFER_PREFIX):
        return None
    base, _, leg = sid.rpartition(":")
    twin = conn.execute("SELECT id FROM transactions WHERE source_id=? AND deleted_at IS NULL",
                        (f"{base}:{'in' if leg == 'out' else 'out'}",)).fetchone()
    return twin[0] if twin else None


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(
    conn: DB,
    start: Optional[str] = Query(None, description="YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD"),
    category: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    clauses = ["deleted_at IS NULL"]
    params: list = []

    if start:
        clauses.append("date >= ?")
        params.append(start)
    if end:
        clauses.append("date <= ?")
        params.append(end)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if account:
        clauses.append("account = ?")
        params.append(account)

    where = " AND ".join(clauses)
    params += [limit, offset]

    rows = conn.execute(
        f"""SELECT t.*, EXISTS(SELECT 1 FROM receipts r WHERE r.transaction_id = t.id) AS has_receipt
            FROM transactions t WHERE {where} ORDER BY date DESC, created_at DESC LIMIT ? OFFSET ?""",
        params,
    ).fetchall()
    return [_row_to_txn(r) for r in rows]


@router.patch("/transactions/{txn_id}", response_model=TransactionOut)
def patch_transaction(txn_id: str, body: TransactionPatch, conn: DB):
    row = conn.execute(
        "SELECT * FROM transactions WHERE id=? AND deleted_at IS NULL", (txn_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Transaction not found")

    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return _row_to_txn(row)
    if updates.get("vehicle_id") == 0:
        updates["vehicle_id"] = None  # explicit "not a vehicle cost"

    # Recalculate transaction_type if category changed
    if "category" in updates:
        updates["transaction_type"] = classify(updates["category"])

    # Apply sign convention for amount changes
    if "amount" in updates:
        txn_type = updates.get("transaction_type", row["transaction_type"])
        sign = updates.pop("sign", None)  # remove sign from DB updates; handle it here
        if txn_type == "Expense":
            updates["amount"] = abs(updates["amount"]) if sign == "+" else -abs(updates["amount"])
        elif txn_type == "Income":
            updates["amount"] = abs(updates["amount"])
        else:
            # Transfer / Finance: respect the sign if explicitly provided, otherwise keep as-is
            updates["amount"] = abs(updates["amount"]) if sign == "+" else -abs(updates["amount"]) if sign == "-" else updates["amount"]
    else:
        updates.pop("sign", None)  # sign without amount is a no-op — don't write it to DB

    # Editing any field marks the row as locally owned (Notion sync won't overwrite it)
    updates["source"] = "local"
    updates["updated_at"] = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    _WRITABLE_COLS = {
        "date", "name", "amount", "category", "subcategory", "account",
        "notes", "transaction_type", "source", "updated_at", "vehicle_id",
    }
    updates = {k: v for k, v in updates.items() if k in _WRITABLE_COLS}

    set_clause = ", ".join(f"{k} = ?" for k in updates)
    conn.execute(
        f"UPDATE transactions SET {set_clause} WHERE id = ?",
        (*updates.values(), txn_id),
    )
    # A paired transfer stays one movement: date, name, notes and the amount (opposite sign) follow.
    twin = _transfer_twin(conn, row)
    if twin:
        shared = {k: v for k, v in updates.items() if k in ("date", "name", "notes", "subcategory", "updated_at", "source")}
        if "amount" in updates:
            shared["amount"] = -updates["amount"]
        if shared:
            conn.execute(f"UPDATE transactions SET {', '.join(f'{k} = ?' for k in shared)} WHERE id = ?",
                         (*shared.values(), twin))
    conn.commit()
    return _row_to_txn(conn.execute("SELECT * FROM transactions WHERE id=?", (txn_id,)).fetchone())


@router.delete("/transactions/{txn_id}")
def delete_transaction(txn_id: str, conn: DB):
    row = conn.execute(
        "SELECT * FROM transactions WHERE id=? AND deleted_at IS NULL", (txn_id,)
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Transaction not found")
    twin = _transfer_twin(conn, row)           # a transfer made in one go goes as one
    for tid in filter(None, (txn_id, twin)):
        conn.execute(
            "UPDATE transactions SET deleted_at=strftime('%Y-%m-%dT%H:%M:%SZ','now'), source='local' WHERE id=?",
            (tid,),
        )
    conn.commit()
    return {"status": "deleted"}


# ── Autocomplete ───────────────────────────────────────────────────────────────

@router.get("/autocomplete/merchants", response_model=list[MerchantSuggestion])
def autocomplete_merchants(
    conn: DB,
    q: str = Query("", min_length=0),
):
    """Past merchants matching a prefix, newest first. Each carries the category
    it is MOST OFTEN filed under (not just the latest — one mis-tag shouldn't
    flip the guess) and that category's most recent subcategory, so the add
    sheet can preselect them. Names group case-insensitively."""
    where = "transaction_type = 'Expense' AND deleted_at IS NULL"
    params: tuple = ()
    if q:
        where += " AND name LIKE ?"
        params = (f"{q}%",)
    rows = conn.execute(
        f"""SELECT name, date, category, subcategory FROM transactions
            WHERE {where} ORDER BY date DESC LIMIT 2000""",
        params,
    ).fetchall()

    merchants: dict[str, dict] = {}
    for r in rows:  # newest first
        key = (r["name"] or "").strip().lower()
        if not key:
            continue
        m = merchants.setdefault(key, {"name": r["name"], "last_used": r["date"] or "",
                                       "cats": {}, "sub": {}})
        if r["category"]:
            m["cats"][r["category"]] = m["cats"].get(r["category"], 0) + 1
            if r["subcategory"]:
                m["sub"].setdefault(r["category"], r["subcategory"])

    out = []
    for m in list(merchants.values())[:10]:
        # Most frequent; ties go to the most recent (dict keeps first-seen = newest order)
        cat = max(m["cats"], key=m["cats"].get) if m["cats"] else None
        out.append(MerchantSuggestion(
            name=m["name"], last_used=m["last_used"], category=cat,
            subcategory=m["sub"].get(cat) if cat else None,
        ))
    return out


@router.get("/autocomplete/subcategories", response_model=list[str])
def autocomplete_subcategories(
    conn: DB,
    category: str = Query(...),
    q: str = Query("", min_length=0),
):
    """Return distinct subcategories for a given category, filtered by optional prefix."""
    if q:
        rows = conn.execute(
            """SELECT DISTINCT subcategory FROM transactions
               WHERE category = ? AND subcategory IS NOT NULL AND subcategory LIKE ? AND deleted_at IS NULL
               ORDER BY subcategory LIMIT 20""",
            (category, f"{q}%"),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT DISTINCT subcategory FROM transactions
               WHERE category = ? AND subcategory IS NOT NULL AND deleted_at IS NULL
               ORDER BY subcategory LIMIT 20""",
            (category,),
        ).fetchall()
    return [r["subcategory"] for r in rows]


# ── Meta / reference data ──────────────────────────────────────────────────────

@router.get("/meta", response_model=MoneyMeta)
def get_meta(conn: DB):
    # Distinct accounts from DB, ordered by most recent use
    account_rows = conn.execute(
        """SELECT account FROM transactions
           WHERE account IS NOT NULL AND deleted_at IS NULL
           GROUP BY account
           ORDER BY MAX(date) DESC"""
    ).fetchall()
    accounts = [r["account"] for r in account_rows]

    # Last-used category and account
    last_row = conn.execute(
        """SELECT category, account FROM transactions
           WHERE source = 'local' AND transaction_type = 'Expense' AND deleted_at IS NULL
           ORDER BY created_at DESC LIMIT 1"""
    ).fetchone()

    defaults = {
        "category": last_row["category"] if last_row else "Restaurant",
        "account": last_row["account"] if last_row else (accounts[0] if accounts else ""),
    }

    # Include special categories (Income, Transfer, etc.) after expense categories
    SPECIAL_UI_CATS = ["Income", "OMYRA", "Transfer", "Finance"]
    all_cats = list(EXPENSE_CATEGORIES) + [c for c in SPECIAL_UI_CATS if c not in EXPENSE_CATEGORIES]
    categories = [
        CategoryMeta(key=c, emoji=CATEGORY_EMOJI.get(c, "💳"))
        for c in all_cats
    ]

    return MoneyMeta(categories=categories, accounts=accounts, defaults=defaults,
                     savings_goal=budgets.savings_goal(conn))


# ── Month summary / budget ─────────────────────────────────────────────────────

@router.get("/summary/month", response_model=MonthSummary)
def month_summary(
    conn: DB,
    month: Optional[str] = Query(None, description="YYYY-MM; defaults to current month"),
):
    if not month:
        month = date.today().strftime("%Y-%m")

    year, mon = int(month[:4]), int(month[5:7])
    dim = _days_in_month(year, mon)
    today = date.today()
    days_elapsed = min(today.day, dim) if today.strftime("%Y-%m") == month else dim

    # Total spent (expenses only)
    spent_row = conn.execute(
        """SELECT COALESCE(-SUM(amount), 0) as total
           FROM transactions
           WHERE strftime('%Y-%m', date) = ?
             AND transaction_type = 'Expense'
             AND deleted_at IS NULL""",
        (month,),
    ).fetchone()
    total_spent = max(0.0, spent_row["total"])

    # Total income
    income_row = conn.execute(
        """SELECT COALESCE(SUM(amount), 0) as total
           FROM transactions
           WHERE strftime('%Y-%m', date) = ?
             AND transaction_type = 'Income'
             AND deleted_at IS NULL""",
        (month,),
    ).fetchone()
    total_income = income_row["total"]

    # Per-category spending
    cat_rows = conn.execute(
        """SELECT category, COALESCE(-SUM(amount), 0) as spent
           FROM transactions
           WHERE strftime('%Y-%m', date) = ?
             AND transaction_type = 'Expense'
             AND deleted_at IS NULL
           GROUP BY category
           ORDER BY spent DESC""",
        (month,),
    ).fetchall()

    budget = budgets.budget_for_month(conn, month)
    total_budget = sum(budget.values())
    pct_time = days_elapsed / dim if dim > 0 else 1

    categories: list[CategoryBudget] = []
    for row in cat_rows:
        cat = row["category"] or "Other"
        spent = max(0.0, row["spent"])  # reimbursements can make net negative; floor at 0
        bgt = budget.get(cat, 0.0)
        remaining = bgt - spent
        vel = (spent / bgt / pct_time) if bgt > 0 and pct_time > 0 else 0.0
        categories.append(CategoryBudget(
            category=cat,
            spent=round(spent, 2),
            budget=round(bgt, 2),
            remaining=round(remaining, 2),
            velocity=round(vel, 2),
            status=_budget_status(spent, bgt, vel),
        ))

    # Overall velocity
    overall_vel = (total_spent / total_budget / pct_time) if total_budget > 0 and pct_time > 0 else 0.0

    return MonthSummary(
        month=month,
        total_spent=round(total_spent, 2),
        total_income=round(total_income, 2),
        total_budget=round(total_budget, 2),
        days_elapsed=days_elapsed,
        days_in_month=dim,
        velocity=round(overall_vel, 2),
        categories=categories,
    )


# ── Trends ────────────────────────────────────────────────────────────────────



@router.get("/trends", response_model=TrendsData)
def get_trends(
    conn: DB,
    months: int = Query(12, ge=1, le=60, description="How many completed months to include"),
):
    """Historical month-by-month spending, income, savings, and streak data."""
    today = date.today()
    current_month = today.strftime("%Y-%m")

    # Gather all distinct months with data, excluding current (incomplete) month
    month_rows = conn.execute(
        """
        SELECT strftime('%Y-%m', date) AS month,
               COALESCE(-SUM(CASE WHEN transaction_type='Expense' THEN amount ELSE 0 END), 0) AS spent,
               COALESCE(SUM(CASE WHEN transaction_type='Income'  THEN amount         ELSE 0 END), 0) AS income
        FROM   transactions
        WHERE  deleted_at IS NULL
          AND  strftime('%Y-%m', date) < ?
        GROUP BY month
        ORDER BY month DESC
        LIMIT ?
        """,
        (current_month, months),
    ).fetchall()

    history: list[MonthHistory] = []
    goal = budgets.savings_goal(conn)
    for r in month_rows:
        m = r["month"]
        spent = round(r["spent"], 2)
        income = round(r["income"], 2)
        savings = round(income - spent, 2)
        savings_rate = round(savings / income, 4) if income > 0 else 0.0
        budget = budgets.budget_for_month(conn, m)
        total_budget = sum(budget.values())
        on_budget = savings >= goal
        history.append(MonthHistory(
            month=m,
            total_spent=spent,
            total_income=income,
            savings=savings,
            savings_rate=savings_rate,
            total_budget=round(total_budget, 2),
            on_budget=on_budget,
        ))

    # Savings streak (consecutive months on budget, most-recent first)
    current_streak = 0
    for h in history:
        if h.on_budget:
            current_streak += 1
        else:
            break

    best_streak = 0
    run = 0
    for h in history:
        if h.on_budget:
            run += 1
            best_streak = max(best_streak, run)
        else:
            run = 0

    success_count = sum(1 for h in history if h.on_budget)
    success_rate = round(success_count / len(history), 4) if history else 0.0

    avg_spent = round(sum(h.total_spent for h in history) / len(history), 2) if history else 0.0
    avg_income = round(sum(h.total_income for h in history) / len(history), 2) if history else 0.0
    avg_savings_rate = round(sum(h.savings_rate for h in history) / len(history), 4) if history else 0.0

    return TrendsData(
        months=list(reversed(history)),  # chronological order for charts
        savings_streak=SavingsStreak(
            current_streak=current_streak,
            best_streak=best_streak,
            success_rate=success_rate,
        ),
        avg_monthly_spent=avg_spent,
        avg_monthly_income=avg_income,
        avg_savings_rate=avg_savings_rate,
    )


@router.get("/trends/categories", response_model=CategoryTrendsData)
def get_category_trends(
    conn: DB,
    months: int = Query(12, ge=1, le=60),
):
    """Historical per-category spending for the last N completed months."""
    current_month = date.today().strftime("%Y-%m")
    start = _month_shift(current_month, -months)
    # A date range, not a row LIMIT: with many categories a LIMIT dropped the oldest months' tail.
    rows = conn.execute("""
        SELECT strftime('%Y-%m', date) AS month,
               category,
               COALESCE(-SUM(amount), 0) AS spent
        FROM transactions
        WHERE deleted_at IS NULL
          AND transaction_type = 'Expense'
          AND strftime('%Y-%m', date) >= ?
          AND strftime('%Y-%m', date) < ?
        GROUP BY month, category
    """, (start, current_month)).fetchall()
    seen_months = sorted({r["month"] for r in rows})

    month_set = set(seen_months)
    items = [
        CategoryMonthSpend(category=r["category"] or "Other", month=r["month"], spent=round(r["spent"], 2))
        for r in rows if r["month"] in month_set
    ]
    categories = sorted(set(i.category for i in items))
    return CategoryTrendsData(
        items=items,
        months=sorted(seen_months),
        categories=categories,
    )


# ── Month overview (deep-dive with burn rate & projections) ────────────────────

@router.get("/overview", response_model=MonthOverview)
def month_overview(
    conn: DB,
    month: Optional[str] = Query(None, description="YYYY-MM; defaults to current month"),
):
    """Current month deep-dive with burn rate, projections, and alerts."""
    if not month:
        month = date.today().strftime("%Y-%m")

    year, mon = int(month[:4]), int(month[5:7])
    dim = _days_in_month(year, mon)
    today = date.today()
    days_elapsed = min(today.day, dim) if today.strftime("%Y-%m") == month else dim
    if days_elapsed == 0:
        days_elapsed = 1

    spent_row = conn.execute(
        """SELECT COALESCE(-SUM(amount), 0) as total FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense' AND deleted_at IS NULL""",
        (month,)
    ).fetchone()
    total_spent = spent_row["total"]

    income_row = conn.execute(
        """SELECT COALESCE(SUM(amount), 0) as total FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Income' AND deleted_at IS NULL""",
        (month,)
    ).fetchone()
    total_income = income_row["total"]

    cat_rows = conn.execute(
        """SELECT category, COALESCE(-SUM(amount), 0) as spent FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense' AND deleted_at IS NULL
           GROUP BY category ORDER BY spent DESC""",
        (month,)
    ).fetchall()

    budget = budgets.budget_for_month(conn, month)
    total_budget = sum(budget.values())
    pct_time = days_elapsed / dim if dim > 0 else 1

    categories: list[CategoryBudget] = []
    alerts: list[BudgetAlert] = []
    fixed_spent = 0.0
    disc_spent = 0.0
    for row in cat_rows:
        cat = row["category"] or "Other"
        spent = max(0.0, row["spent"])  # floor at 0 when reimbursements exceed spending
        bgt = budget.get(cat, 0.0)
        remaining = bgt - spent
        is_fixed = cat in FIXED_RECURRING_CATEGORIES
        if is_fixed:
            fixed_spent += spent
            # A fixed bill is amortised over the whole month: pace is meaningless,
            # only exceeding the budget matters.
            vel = (spent / bgt) if bgt > 0 else 0.0
            status = "Over Budget" if bgt > 0 and spent > bgt else ("No Budget" if bgt == 0 else "OK")
        else:
            disc_spent += spent
            vel = (spent / bgt / pct_time) if bgt > 0 and pct_time > 0 else 0.0
            status = _budget_status(spent, bgt, vel)
        categories.append(CategoryBudget(
            category=cat, spent=round(spent, 2), budget=round(bgt, 2),
            remaining=round(remaining, 2), velocity=round(vel, 2), status=status,
            is_fixed=is_fixed,
        ))
        if status in ("Over Budget", "Over Pace"):
            alerts.append(BudgetAlert(
                category=cat, velocity=round(vel, 2), spent=round(spent, 2),
                budget=round(bgt, 2), status=status,
            ))

    fixed_budget = sum(v for k, v in budget.items() if k in FIXED_RECURRING_CATEGORIES)
    disc_budget = total_budget - fixed_budget

    overall_vel = (total_spent / total_budget / pct_time) if total_budget > 0 and pct_time > 0 else 0.0
    adj_vel = (disc_spent / disc_budget / pct_time) if disc_budget > 0 and pct_time > 0 else 0.0
    daily_burn = total_spent / days_elapsed if days_elapsed > 0 else 0.0
    projected = daily_burn * dim
    # Income the month will end with (this month's salary from the roster
    # estimate if it hasn't landed yet), so savings aren't read off spending alone.
    inc = income_projection.project(conn, month, total_income)
    projected_savings = inc["projected_income"] - projected

    # Adjusted projection: fixed bills count as the full monthly amount; the
    # discretionary part is paced forward — but a large one-off purchase that
    # already happened must NOT be extrapolated as if it recurs every day.
    # So split discretionary spend into recurring (paced) and one-off (lumps):
    # one-offs count once (they're already in disc_spent); only the recurring
    # rate is projected onto the remaining days.
    disc_amts = sorted(
        abs(r["amount"]) for r in conn.execute(
            """SELECT amount, category FROM transactions
               WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense'
                 AND deleted_at IS NULL AND amount < 0""",
            (month,),
        ).fetchall()
        if (r["category"] or "Other") not in FIXED_RECURRING_CATEGORIES
    )
    median_txn = disc_amts[len(disc_amts) // 2] if disc_amts else 0.0
    oneoff_threshold = max(100.0, 4.0 * median_txn)
    oneoff_disc = sum(a for a in disc_amts if a >= oneoff_threshold)
    recurring_disc = max(0.0, disc_spent - oneoff_disc)
    remaining_days = max(0, dim - days_elapsed)
    recurring_daily = recurring_disc / days_elapsed if days_elapsed > 0 else 0.0
    projected_adj = disc_spent + recurring_daily * remaining_days + max(fixed_spent, fixed_budget)
    projected_savings_adj = inc["projected_income"] - projected_adj

    return MonthOverview(
        month=month,
        total_spent=round(total_spent, 2),
        total_income=round(total_income, 2),
        total_budget=round(total_budget, 2),
        days_elapsed=days_elapsed,
        days_in_month=dim,
        velocity=round(overall_vel, 2),
        daily_burn_rate=round(daily_burn, 2),
        projected_month_end=round(projected, 2),
        projected_savings=round(projected_savings, 2),
        categories=categories,
        alerts=alerts,
        adjusted_velocity=round(adj_vel, 2),
        fixed_spent=round(fixed_spent, 2),
        fixed_budget=round(fixed_budget, 2),
        discretionary_spent=round(disc_spent, 2),
        discretionary_budget=round(disc_budget, 2),
        projected_month_end_adjusted=round(projected_adj, 2),
        projected_savings_adjusted=round(projected_savings_adj, 2),
        **inc,
    )


# ── Historical trends (MoM / YoY comparisons) ─────────────────────────────────

@router.get("/trends/historical", response_model=HistoricalData)
def get_historical(
    conn: DB,
    months: int = Query(24, ge=1, le=60),
):
    today = date.today()
    current_month = today.strftime("%Y-%m")

    rows = conn.execute(
        """SELECT strftime('%Y-%m', date) AS month,
                  COALESCE(-SUM(CASE WHEN transaction_type='Expense' THEN amount ELSE 0 END), 0) AS spent,
                  COALESCE(SUM(CASE WHEN transaction_type='Income'  THEN amount         ELSE 0 END), 0) AS income
           FROM transactions
           WHERE deleted_at IS NULL AND strftime('%Y-%m', date) < ?
           GROUP BY month ORDER BY month DESC LIMIT ?""",
        (current_month, months)
    ).fetchall()

    # Build dict for MoM/YoY lookups
    data: dict[str, dict] = {}
    for r in rows:
        m, spent, income = r["month"], round(r["spent"], 2), round(r["income"], 2)
        savings = round(income - spent, 2)
        data[m] = {"income": income, "spent": spent, "savings": savings,
                   "savings_rate": round(savings / income, 4) if income > 0 else 0.0}

    months_list = sorted(data.keys())

    details: list[MonthDetail] = []
    for i, m in enumerate(months_list):
        d = data[m]
        # MoM
        mom_inc = mom_exp = None
        if i > 0:
            prev = data[months_list[i - 1]]
            if prev["income"] > 0:
                mom_inc = round((d["income"] - prev["income"]) / prev["income"], 4)
            if prev["spent"] > 0:
                mom_exp = round((d["spent"] - prev["spent"]) / prev["spent"], 4)
        # YoY
        yoy_inc = yoy_exp = None
        yr, mn = m[:4], m[5:]
        prev_yr_m = f"{int(yr)-1}-{mn}"
        if prev_yr_m in data:
            pv = data[prev_yr_m]
            if pv["income"] > 0:
                yoy_inc = round((d["income"] - pv["income"]) / pv["income"], 4)
            if pv["spent"] > 0:
                yoy_exp = round((d["spent"] - pv["spent"]) / pv["spent"], 4)

        details.append(MonthDetail(
            month=m, income=d["income"], spent=d["spent"],
            savings=d["savings"], savings_rate=d["savings_rate"],
            mom_income_pct=mom_inc, mom_expenses_pct=mom_exp,
            yoy_income_pct=yoy_inc, yoy_expenses_pct=yoy_exp,
        ))

    avg_inc = round(sum(d["income"] for d in data.values()) / len(data), 2) if data else 0.0
    avg_sp = round(sum(d["spent"] for d in data.values()) / len(data), 2) if data else 0.0
    avg_sr = round(sum(d["savings_rate"] for d in data.values()) / len(data), 4) if data else 0.0

    return HistoricalData(months=details, avg_monthly_income=avg_inc,
                          avg_monthly_spent=avg_sp, avg_savings_rate=avg_sr)


# ── Forecast (3-month rolling average) ────────────────────────────────────────

@router.get("/trends/forecast", response_model=ForecastData)
def get_forecast(conn: DB):
    today = date.today()
    current_month = today.strftime("%Y-%m")

    rows = conn.execute(
        """SELECT strftime('%Y-%m', date) AS month,
                  COALESCE(-SUM(CASE WHEN transaction_type='Expense' THEN amount ELSE 0 END), 0) AS spent,
                  COALESCE(SUM(CASE WHEN transaction_type='Income'  THEN amount         ELSE 0 END), 0) AS income
           FROM transactions
           WHERE deleted_at IS NULL AND strftime('%Y-%m', date) < ?
           GROUP BY month ORDER BY month DESC LIMIT 3""",
        (current_month,)
    ).fetchall()

    if not rows:
        return ForecastData(predicted_spent=0, predicted_income=0, predicted_savings=0, based_on_months=[])

    months_used = [r["month"] for r in rows]
    avg_spent = round(sum(r["spent"] for r in rows) / len(rows), 2)
    avg_income = round(sum(r["income"] for r in rows) / len(rows), 2)

    return ForecastData(
        predicted_spent=avg_spent,
        predicted_income=avg_income,
        predicted_savings=round(avg_income - avg_spent, 2),
        based_on_months=months_used,
    )


# ── Portfolio / account balances ───────────────────────────────────────────────

@router.get("/portfolio", response_model=PortfolioSummary)
def get_portfolio(conn: DB):
    """Calculate account balances using Account Setup as reference point."""
    account_rows = conn.execute(
        """SELECT DISTINCT account FROM transactions
           WHERE account IS NOT NULL AND deleted_at IS NULL"""
    ).fetchall()

    types = _account_types(conn)
    accounts: list[AccountBalance] = []

    for ar in account_rows:
        acct = ar["account"]

        # Find latest Account Setup for this account
        setup = conn.execute(
            """SELECT amount, date FROM transactions
               WHERE account=? AND category='Account Setup' AND deleted_at IS NULL
               ORDER BY date DESC LIMIT 1""",
            (acct,)
        ).fetchone()

        if setup:
            initial = setup["amount"]
            cutoff = setup["date"]
            subsequent = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) as net FROM transactions
                   WHERE account=? AND date > ? AND category != 'Account Setup' AND deleted_at IS NULL""",
                (acct, cutoff)
            ).fetchone()["net"]
            balance = initial + subsequent
        else:
            # No setup entry — sum all transactions
            balance = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) as net FROM transactions
                   WHERE account=? AND category != 'Account Setup' AND deleted_at IS NULL""",
                (acct,)
            ).fetchone()["net"]

        # Classify account type (user-managed table wins over config dicts)
        acct_type = types.get(acct, "Unknown")

        accounts.append(AccountBalance(name=acct, balance=round(balance, 2), account_type=acct_type))

    # Sort by balance descending
    accounts.sort(key=lambda a: a.balance, reverse=True)

    total_net = sum(a.balance for a in accounts)
    total_inv = sum(a.balance for a in accounts if a.account_type in INVESTMENT_TYPES)
    total_liq = sum(a.balance for a in accounts if a.account_type in LIQUID_TYPES)

    return PortfolioSummary(
        accounts=accounts,
        total_net_worth=round(total_net, 2),
        total_investments=round(total_inv, 2),
        total_liquid=round(total_liq, 2),
        investment_pct=round(total_inv / total_net * 100, 1) if total_net > 0 else 0.0,
        liquid_pct=round(total_liq / total_net * 100, 1) if total_net > 0 else 0.0,
    )


# ── Account management (user-created accounts) ────────────────────────────────

@router.get("/accounts", response_model=list[AccountInfo])
def list_accounts(conn: DB, active_only: bool = Query(False)):
    """Every known account with its resolved type.

    Merges three sources so the UI can offer a complete picture:
      1. the user-managed `accounts` table,
      2. account names appearing on transactions,
      3. account names appearing on holdings.
    Accounts not in the table are reported with their config-derived type (or
    "Unknown"). Sorted so investment accounts group after cash, then by name.
    """
    types = _account_types(conn)

    inactive: set[str] = set()
    table_names: set[str] = set()
    try:
        for r in conn.execute("SELECT name, account_type, is_active FROM accounts").fetchall():
            table_names.add(r["name"])
            if not r["is_active"]:
                inactive.add(r["name"])
    except sqlite3.OperationalError:
        pass

    names: set[str] = set(table_names)
    for r in conn.execute(
        """SELECT DISTINCT account FROM transactions
             WHERE account IS NOT NULL AND deleted_at IS NULL
           UNION SELECT DISTINCT account FROM holdings"""
    ).fetchall():
        if r["account"]:
            names.add(r["account"])

    out = [
        AccountInfo(
            name=n,
            account_type=types.get(n, "Unknown"),
            is_active=n not in inactive,
        )
        for n in names
    ]
    if active_only:
        out = [a for a in out if a.is_active]
    out.sort(key=lambda a: (a.account_type in INVESTMENT_TYPES, a.name.lower()))
    return out


@router.get("/accounts/{name}/balance")
def account_balance(name: str, conn: DB):
    """Daybook's balance for one cash account (same rule as the portfolio's Cash list),
    to reconcile against the bank app. null for investment accounts."""
    match = next((a for a in _compute_liquid_accounts(conn) if a.name == name), None)
    return {"name": name, "balance": match.balance if match else None,
            "account_type": match.account_type if match else None}


@router.post("/accounts", response_model=AccountInfo, status_code=201)
def create_account(body: AccountCreate, conn: DB):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Account name is required")
    if body.account_type not in ACCOUNT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"account_type must be one of {', '.join(ACCOUNT_TYPES)}",
        )
    # Upsert: creating an account that already exists just (re)sets its type and
    # reactivates it — idempotent, and lets a legacy "Unknown" account be typed.
    conn.execute(
        """INSERT INTO accounts (name, account_type, is_active) VALUES (?, ?, 1)
           ON CONFLICT(name) DO UPDATE SET
             account_type = excluded.account_type,
             is_active = 1,
             updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')""",
        (name, body.account_type),
    )
    conn.commit()
    return AccountInfo(name=name, account_type=body.account_type, is_active=True)


@router.patch("/accounts/{name}", response_model=AccountInfo)
def patch_account(name: str, body: AccountPatch, conn: DB):
    row = conn.execute("SELECT * FROM accounts WHERE name = ?", (name,)).fetchone()
    fields: dict = {}
    if body.account_type is not None:
        if body.account_type not in ACCOUNT_TYPES:
            raise HTTPException(
                status_code=422,
                detail=f"account_type must be one of {', '.join(ACCOUNT_TYPES)}",
            )
        fields["account_type"] = body.account_type
    if body.is_active is not None:
        fields["is_active"] = 1 if body.is_active else 0

    if not row:
        # Typing a legacy (config/derived) account for the first time — insert it.
        if "account_type" not in fields:
            raise HTTPException(status_code=404, detail="Account not found")
        conn.execute(
            "INSERT INTO accounts (name, account_type, is_active) VALUES (?, ?, ?)",
            (name, fields["account_type"], fields.get("is_active", 1)),
        )
    elif fields:
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE accounts SET {set_clause}, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE name = ?",
            list(fields.values()) + [name],
        )
    conn.commit()
    types = _account_types(conn)
    is_active = True
    r2 = conn.execute("SELECT is_active FROM accounts WHERE name = ?", (name,)).fetchone()
    if r2:
        is_active = bool(r2["is_active"])
    return AccountInfo(name=name, account_type=types.get(name, "Unknown"), is_active=is_active)


@router.post("/accounts/{from_account}/transfer-holdings", response_model=TransferHoldingsResult)
def transfer_account_holdings(from_account: str, body: TransferHoldingsBody, conn: DB):
    """Move ("traspàs") every active holding from one account to another.

    Used when a broker transfers positions between accounts without a sale —
    the shares are unchanged, only the custody account differs. No cash txn is
    booked and no realized P&L is recorded, unlike a sell. When the destination
    already holds the same ticker, the two positions are merged (quantities and
    cost bases summed, earliest purchase date kept) so there's one clean lot.
    """
    to_account = body.to_account.strip()
    if not to_account:
        raise HTTPException(status_code=422, detail="Destination account is required")
    if to_account == from_account:
        raise HTTPException(status_code=422, detail="Source and destination are the same account")

    sources = conn.execute(
        "SELECT * FROM holdings WHERE account = ? AND is_active = 1", (from_account,)
    ).fetchall()
    if not sources:
        raise HTTPException(status_code=404, detail=f"No active holdings in {from_account}")

    moved = merged = 0
    for src in sources:
        # Destination holding with the same ticker (active) → merge into it.
        target = conn.execute(
            """SELECT * FROM holdings
               WHERE account = ? AND ticker = ? AND is_active = 1 AND id != ?""",
            (to_account, src["ticker"], src["id"]),
        ).fetchone()

        if target:
            new_qty = target["quantity"] + src["quantity"]
            # Cost basis is additive; keep NULL only if BOTH are unknown.
            if src["cost_basis_eur"] is None and target["cost_basis_eur"] is None:
                new_cost = None
            else:
                new_cost = (target["cost_basis_eur"] or 0.0) + (src["cost_basis_eur"] or 0.0)
            first_bought = min(
                d for d in (target["first_bought_at"], src["first_bought_at"]) if d
            ) if (target["first_bought_at"] or src["first_bought_at"]) else None

            conn.execute(
                """UPDATE holdings SET quantity = ?, cost_basis_eur = ?, first_bought_at = ?,
                       updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                   WHERE id = ?""",
                (new_qty, new_cost, first_bought, target["id"]),
            )
            # Re-home any DCA plans, then retire the source lot.
            conn.execute(
                "UPDATE investment_plans SET holding_id = ? WHERE holding_id = ?",
                (target["id"], src["id"]),
            )
            conn.execute("DELETE FROM holdings WHERE id = ?", (src["id"],))
            merged += 1
        else:
            # No collision — reassign the account and regenerate the id slug so
            # it stays consistent with the "{account}-{ticker}" convention.
            new_id = f"{_slugify(to_account)}-{_slugify(src['ticker'])}"
            if new_id != src["id"] and conn.execute(
                "SELECT 1 FROM holdings WHERE id = ?", (new_id,)
            ).fetchone():
                # Slug already taken (e.g. an inactive lot) — keep the old id to
                # avoid a primary-key clash; only the account column changes.
                new_id = src["id"]
            if new_id != src["id"]:
                conn.execute(
                    "UPDATE holding_snapshots SET holding_id = ? WHERE holding_id = ?",
                    (new_id, src["id"]),
                )
                conn.execute(
                    "UPDATE investment_plans SET holding_id = ? WHERE holding_id = ?",
                    (new_id, src["id"]),
                )
            conn.execute(
                """UPDATE holdings SET id = ?, account = ?,
                       updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                   WHERE id = ?""",
                (new_id, to_account, src["id"]),
            )
            moved += 1

    conn.commit()
    return TransferHoldingsResult(moved=moved, merged=merged, to_account=to_account)


# ── Spending patterns (by day-of-week and week-of-month) ──────────────────────

@router.get("/spending/patterns", response_model=SpendingPatterns)
def get_spending_patterns(
    conn: DB,
    month: Optional[str] = Query(None, description="YYYY-MM; defaults to current month"),
):
    if not month:
        month = date.today().strftime("%Y-%m")

    DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

    day_rows = conn.execute(
        """SELECT strftime('%w', date) AS dow,
                  COALESCE(-SUM(amount), 0) AS total
           FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense' AND deleted_at IS NULL
           GROUP BY dow ORDER BY dow""",
        (month,)
    ).fetchall()

    by_day_map = {str(i): 0.0 for i in range(7)}
    for r in day_rows:
        by_day_map[r["dow"]] = round(r["total"], 2)

    by_day = [DaySpend(day_name=DAY_NAMES[i], total=by_day_map[str(i)]) for i in range(7)]

    week_rows = conn.execute(
        """SELECT CAST(strftime('%d', date) AS INTEGER) AS day_num,
                  COALESCE(-SUM(amount), 0) AS total
           FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense' AND deleted_at IS NULL
           GROUP BY day_num ORDER BY day_num""",
        (month,)
    ).fetchall()

    week_map: dict[int, float] = {}
    for r in week_rows:
        week_num = (r["day_num"] - 1) // 7 + 1
        week_map[week_num] = week_map.get(week_num, 0.0) + r["total"]

    by_week = [WeekSpend(week_num=wk, total=round(tot, 2)) for wk, tot in sorted(week_map.items())]

    return SpendingPatterns(by_day=by_day, by_week=by_week)


# ── Category lifetime stats ────────────────────────────────────────────────────

@router.get("/categories/stats", response_model=list[CategoryStats])
def get_category_stats(
    conn: DB,
    months: int = Query(12, ge=1, le=60),
):
    today = date.today()
    current_month = today.strftime("%Y-%m")
    start_month = today.replace(day=1)
    from datetime import timedelta
    for _ in range(months - 1):
        start_month = (start_month - timedelta(days=1)).replace(day=1)
    start_str = start_month.strftime("%Y-%m")

    rows = conn.execute(
        """SELECT category,
                  COALESCE(-SUM(amount), 0) AS total,
                  COUNT(*) AS cnt,
                  MIN(ABS(amount)) AS min_tx,
                  MAX(ABS(amount)) AS max_tx,
                  COUNT(DISTINCT strftime('%Y-%m', date)) AS num_months
           FROM transactions
           WHERE deleted_at IS NULL AND transaction_type='Expense'
             AND strftime('%Y-%m', date) >= ? AND strftime('%Y-%m', date) < ?
           GROUP BY category ORDER BY total DESC""",
        (start_str, current_month)
    ).fetchall()

    # Subcategory breakdown per category
    sub_rows = conn.execute(
        """SELECT category, subcategory,
                  COALESCE(-SUM(amount), 0) AS total,
                  COUNT(*) AS cnt,
                  MIN(ABS(amount)) AS min_tx,
                  MAX(ABS(amount)) AS max_tx
           FROM transactions
           WHERE deleted_at IS NULL AND transaction_type='Expense'
             AND subcategory IS NOT NULL AND subcategory != ''
             AND strftime('%Y-%m', date) >= ? AND strftime('%Y-%m', date) < ?
           GROUP BY category, subcategory ORDER BY total DESC""",
        (start_str, current_month)
    ).fetchall()

    def _variance_flag(min_tx: float, max_tx: float, count: int, total: float) -> bool:
        if count <= 3 or count == 0:
            return False
        avg = total / count
        return avg > 0 and (max_tx - min_tx) > 2 * avg

    subs_by_cat: dict[str, list[SubcategoryBreakdown]] = {}
    for s in sub_rows:
        cat = s["category"] or "Other"
        if cat not in subs_by_cat:
            subs_by_cat[cat] = []
        subs_by_cat[cat].append(SubcategoryBreakdown(
            subcategory=s["subcategory"],
            total=round(s["total"], 2),
            count=s["cnt"],
            variance_flag=_variance_flag(s["min_tx"], s["max_tx"], s["cnt"], s["total"]),
        ))

    grand_total = sum(r["total"] for r in rows) or 1.0

    result: list[CategoryStats] = []
    for r in rows:
        cat = r["category"] or "Other"
        total = round(r["total"], 2)
        nm = r["num_months"] if r["num_months"] > 0 else 1
        result.append(CategoryStats(
            category=cat,
            total=total,
            avg_per_month=round(total / nm, 2),
            count=r["cnt"],
            min_tx=round(r["min_tx"], 2),
            max_tx=round(r["max_tx"], 2),
            pct_of_total=round(total / grand_total * 100, 1),
            subcategories=subs_by_cat.get(cat, []),
            variance_flag=_variance_flag(r["min_tx"], r["max_tx"], r["cnt"], total),
        ))

    return result


# ── CSV Export ────────────────────────────────────────────────────────────────

@router.get("/transactions/export")
def export_transactions(
    conn: DB,
    start: Optional[str] = Query(None, description="YYYY-MM-DD inclusive lower bound"),
    end: Optional[str] = Query(None, description="YYYY-MM-DD inclusive upper bound"),
    category: Optional[str] = Query(None),
    account: Optional[str] = Query(None),
):
    """Download transactions as CSV for offline pattern analysis.

    Unfiltered by default (full history). Optional start/end/category/account
    narrow the export so the button can hand off the month currently on screen.
    Includes subcategory so spending can be drilled down in a spreadsheet.
    """
    clauses = ["deleted_at IS NULL"]
    params: list = []
    if start:
        clauses.append("date >= ?"); params.append(start)
    if end:
        clauses.append("date <= ?"); params.append(end)
    if category:
        clauses.append("category = ?"); params.append(category)
    if account:
        clauses.append("account = ?"); params.append(account)

    rows = conn.execute(
        f"""SELECT date, name, amount, category, subcategory, account, transaction_type, notes, source
           FROM transactions
           WHERE {' AND '.join(clauses)}
           ORDER BY date DESC, created_at DESC""",
        params,
    ).fetchall()

    def generate():
        buf = io.StringIO()
        writer = _csv.writer(buf)
        writer.writerow(["date", "name", "amount", "category", "subcategory",
                         "account", "transaction_type", "notes", "source"])
        for r in rows:
            writer.writerow([r["date"], r["name"], r["amount"], r["category"] or "",
                             r["subcategory"] or "", r["account"] or "", r["transaction_type"],
                             r["notes"] or "", r["source"]])
        yield buf.getvalue()

    suffix = f"_{start}_{end}" if (start or end) else ""
    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=transactions{suffix}.csv"},
    )


# ── Anomaly Detection ─────────────────────────────────────────────────────────

@router.get("/anomalies", response_model=AnomalyReport)
def get_anomalies(
    conn: DB,
    month: Optional[str] = Query(None, description="YYYY-MM; defaults to current month"),
):
    """Flag unusually large transactions and category spending spikes."""
    if not month:
        month = date.today().strftime("%Y-%m")

    # --- Per-category avg purchase size over last 12 completed months ---
    # Outflows only: a refund is money coming back, never an "unusually large purchase".
    cat_avg_rows = conn.execute(
        """SELECT category, AVG(-amount) as avg_amt
           FROM transactions
           WHERE transaction_type = 'Expense'
             AND amount < 0
             AND deleted_at IS NULL
             AND strftime('%Y-%m', date) < ?
           GROUP BY category""",
        (month,),
    ).fetchall()
    cat_avg: dict[str, float] = {r["category"]: r["avg_amt"] for r in cat_avg_rows if r["category"]}

    # --- Flag large purchases in target month (> 3× category avg) ---
    # Fixed bills (rent) are expected to dwarf the category's small purchases.
    txn_rows = conn.execute(
        """SELECT id, date, name, amount, category, account
           FROM transactions
           WHERE transaction_type = 'Expense'
             AND amount < 0
             AND deleted_at IS NULL
             AND strftime('%Y-%m', date) = ?""",
        (month,),
    ).fetchall()

    large_txns: list[LargeTxAnomaly] = []
    for r in txn_rows:
        cat = r["category"]
        if cat in FIXED_RECURRING_CATEGORIES:
            continue
        avg = cat_avg.get(cat, 0.0)
        if avg > 0 and abs(r["amount"]) > 3 * avg:
            large_txns.append(LargeTxAnomaly(
                id=r["id"], date=r["date"], name=r["name"], amount=r["amount"],
                category=cat, account=r["account"],
                ratio=round(abs(r["amount"]) / avg, 1),
            ))

    # --- Per-category avg monthly spend over last 12 completed months ---
    hist_rows = conn.execute(
        """SELECT category,
                  strftime('%Y-%m', date) AS mon,
                  -SUM(amount) AS spent
           FROM transactions
           WHERE transaction_type = 'Expense'
             AND deleted_at IS NULL
             AND strftime('%Y-%m', date) < ?
           GROUP BY category, mon""",
        (month,),
    ).fetchall()

    # Build {category: [monthly_spent]} with at least 3 months of data
    from collections import defaultdict
    cat_history: dict[str, list[float]] = defaultdict(list)
    for r in hist_rows:
        if r["category"]:
            cat_history[r["category"]].append(max(0.0, r["spent"]))

    # Current month spending per category
    cur_rows = conn.execute(
        """SELECT category, -SUM(amount) AS spent
           FROM transactions
           WHERE transaction_type = 'Expense'
             AND deleted_at IS NULL
             AND strftime('%Y-%m', date) = ?
           GROUP BY category""",
        (month,),
    ).fetchall()

    spikes: list[CategorySpikeAnomaly] = []
    for r in cur_rows:
        cat = r["category"]
        if not cat:
            continue
        history = cat_history.get(cat, [])
        if len(history) < 3:
            continue  # not enough history
        avg = sum(history) / len(history)
        current = max(0.0, r["spent"])
        if avg > 0 and current > 1.5 * avg:
            spikes.append(CategorySpikeAnomaly(
                category=cat,
                current_spent=round(current, 2),
                avg_spent=round(avg, 2),
                ratio=round(current / avg, 2),
            ))

    spikes.sort(key=lambda s: s.ratio, reverse=True)

    return AnomalyReport(
        month=month,
        large_transactions=large_txns,
        category_spikes=spikes,
    )


# ── Intelligence layer (Track A-II) ───────────────────────────────────────────

def _month_shift(month: str, delta: int) -> str:
    """YYYY-MM shifted by delta months."""
    y, m = int(month[:4]), int(month[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def _completed_month_series(
    conn: sqlite3.Connection, window_months: int
) -> list[MonthlySeriesPoint]:
    """Expenses/income/savings per completed month, ascending, over the window."""
    current_month = date.today().strftime("%Y-%m")
    start = _month_shift(current_month, -window_months)
    rows = conn.execute(
        """SELECT strftime('%Y-%m', date) AS mon,
                  COALESCE(-SUM(CASE WHEN transaction_type='Expense' THEN amount END), 0) AS expenses,
                  COALESCE(SUM(CASE WHEN transaction_type='Income' THEN amount END), 0) AS income
           FROM transactions
           WHERE deleted_at IS NULL
             AND strftime('%Y-%m', date) >= ? AND strftime('%Y-%m', date) < ?
           GROUP BY mon ORDER BY mon""",
        (start, current_month),
    ).fetchall()
    return [
        MonthlySeriesPoint(
            month=r["mon"],
            expenses=round(r["expenses"], 2),
            income=round(r["income"], 2),
            savings=round(r["income"] - r["expenses"], 2),
        )
        for r in rows
    ]


@router.get("/waterfall", response_model=WaterfallData)
def get_waterfall(
    conn: DB,
    month: Optional[str] = Query(None, description="YYYY-MM; defaults to current month"),
):
    """Income → per-category expenses → savings, for a waterfall chart."""
    if not month:
        month = date.today().strftime("%Y-%m")

    income_row = conn.execute(
        """SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Income' AND deleted_at IS NULL""",
        (month,),
    ).fetchone()
    income = income_row["total"]

    cat_rows = conn.execute(
        """SELECT category, COALESCE(-SUM(amount), 0) AS spent FROM transactions
           WHERE strftime('%Y-%m', date)=? AND transaction_type='Expense' AND deleted_at IS NULL
           GROUP BY category HAVING spent > 0 ORDER BY spent DESC""",
        (month,),
    ).fetchall()

    categories = [
        WaterfallItem(name=r["category"] or "Other", amount=round(r["spent"], 2))
        for r in cat_rows
    ]
    total_expenses = sum(c.amount for c in categories)
    savings = income - total_expenses

    return WaterfallData(
        month=month,
        income=round(income, 2),
        categories=categories,
        savings=round(savings, 2),
        savings_rate=round(savings / income, 4) if income > 0 else 0.0,
    )


@router.get("/efficiency", response_model=EfficiencyData)
def get_efficiency(
    conn: DB,
    window: int = Query(12, ge=3, le=60, description="Window in completed months"),
):
    """Per-category recoverable savings: actual avg vs budget vs an aggressive cap
    (25th percentile of historical monthly spend)."""
    current_month = date.today().strftime("%Y-%m")
    start = _month_shift(current_month, -window)
    budget = budgets.budget_for_month(conn, current_month)

    rows = conn.execute(
        """SELECT category, strftime('%Y-%m', date) AS mon, -SUM(amount) AS spent
           FROM transactions
           WHERE deleted_at IS NULL AND transaction_type='Expense'
             AND strftime('%Y-%m', date) >= ? AND strftime('%Y-%m', date) < ?
           GROUP BY category, mon""",
        (start, current_month),
    ).fetchall()

    from collections import defaultdict
    per_cat: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        per_cat[r["category"] or "Other"].append(max(0.0, r["spent"]))

    def _p25(values: list[float]) -> float:
        s = sorted(values)
        if not s:
            return 0.0
        # Linear-interpolated 25th percentile
        k = 0.25 * (len(s) - 1)
        lo = int(k)
        hi = min(lo + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)

    out: list[EfficiencyRow] = []
    for cat, spends in per_cat.items():
        if len(spends) < 3:
            continue  # not enough history for a meaningful cap
        avg_actual = sum(spends) / len(spends)
        bgt = budget.get(cat, 0.0)
        cap = min(bgt, _p25(spends)) if bgt > 0 else _p25(spends)
        recoverable = max(0.0, avg_actual - cap)
        if bgt > 0 and avg_actual > bgt:
            flag = "over_budget"
        elif recoverable > 1.0:
            flag = "recoverable"
        else:
            flag = "efficient"
        out.append(EfficiencyRow(
            category=cat,
            avg_actual=round(avg_actual, 2),
            budget=round(bgt, 2),
            aggressive_cap=round(cap, 2),
            recoverable_per_month=round(recoverable, 2),
            flag=flag,
        ))

    out.sort(key=lambda r: r.recoverable_per_month, reverse=True)
    return EfficiencyData(
        window_months=window,
        rows=out,
        total_recoverable=round(sum(r.recoverable_per_month for r in out), 2),
    )


@router.get("/anomalies/monthly", response_model=MonthlyAnomalyReport)
def get_monthly_anomalies(
    conn: DB,
    window: int = Query(24, ge=6, le=60, description="Window in completed months"),
):
    """Whole-month outliers: expenses/income/savings vs the window mean (Z-score)."""
    series = _completed_month_series(conn, window)

    anomalies: list[MonthlyAnomaly] = []
    for metric in ("expenses", "income", "savings"):
        values = [getattr(p, metric) for p in series]
        if len(values) < 6:
            continue  # too little history for meaningful Z-scores
        mean = sum(values) / len(values)
        var = sum((v - mean) ** 2 for v in values) / len(values)
        std = var ** 0.5
        if std == 0:
            continue
        for p in series:
            z = (getattr(p, metric) - mean) / std
            if abs(z) >= 2.0:
                anomalies.append(MonthlyAnomaly(
                    month=p.month,
                    metric=metric,
                    value=getattr(p, metric),
                    mean=round(mean, 2),
                    std=round(std, 2),
                    z_score=round(z, 2),
                    severity="high" if abs(z) >= 2.5 else "medium",
                ))

    anomalies.sort(key=lambda a: abs(a.z_score), reverse=True)
    return MonthlyAnomalyReport(window_months=window, series=series, anomalies=anomalies)


@router.get("/seasonal", response_model=SeasonalData)
def get_seasonal(conn: DB):
    """Average expenses/income by calendar month across all completed months."""
    current_month = date.today().strftime("%Y-%m")
    rows = conn.execute(
        """SELECT strftime('%m', date) AS cal_mon,
                  strftime('%Y-%m', date) AS mon,
                  COALESCE(-SUM(CASE WHEN transaction_type='Expense' THEN amount END), 0) AS expenses,
                  COALESCE(SUM(CASE WHEN transaction_type='Income' THEN amount END), 0) AS income
           FROM transactions
           WHERE deleted_at IS NULL AND strftime('%Y-%m', date) < ?
           GROUP BY mon ORDER BY mon""",
        (current_month,),
    ).fetchall()

    LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
              "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    from collections import defaultdict
    exp_by_cal: dict[int, list[float]] = defaultdict(list)
    inc_by_cal: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        cal = int(r["cal_mon"])
        exp_by_cal[cal].append(r["expenses"])
        inc_by_cal[cal].append(r["income"])

    months: list[SeasonalMonth] = []
    for m in range(1, 13):
        exps = exp_by_cal.get(m, [])
        incs = inc_by_cal.get(m, [])
        avg_e = sum(exps) / len(exps) if exps else 0.0
        avg_i = sum(incs) / len(incs) if incs else 0.0
        months.append(SeasonalMonth(
            month_num=m,
            label=LABELS[m - 1],
            avg_expenses=round(avg_e, 2),
            avg_income=round(avg_i, 2),
            avg_savings=round(avg_i - avg_e, 2),
            n_years=len(exps),
        ))

    with_data = [m for m in months if m.n_years > 0]
    most_expensive = max(with_data, key=lambda m: m.avg_expenses).label if with_data else None
    cheapest = min(with_data, key=lambda m: m.avg_expenses).label if with_data else None

    return SeasonalData(months=months, most_expensive=most_expensive, cheapest=cheapest)


@router.get("/daily-totals")
def daily_totals(
    conn: DB,
    start: str = Query(...),
    end: str = Query(...),
):
    """
    Per-day spend totals for the week-charts view.
    Returns [{date, total_spend, by_category: {cat: amount}}] for each day in [start, end].
    Only expense transactions (amount < 0) are counted.
    """
    from datetime import datetime, timedelta as td

    rows = conn.execute(
        """
        SELECT date,
               ABS(SUM(CASE WHEN amount < 0 THEN amount ELSE 0 END)) AS total_spend,
               category
        FROM transactions
        WHERE date BETWEEN ? AND ?
          AND deleted_at IS NULL
          AND LOWER(transaction_type) NOT IN ('income', 'transfer', 'finance')
        GROUP BY date, category
        ORDER BY date
        """,
        (start, end),
    ).fetchall()

    # Build spine
    d0 = datetime.strptime(start, "%Y-%m-%d").date()
    d1 = datetime.strptime(end, "%Y-%m-%d").date()
    dates = []
    cur = d0
    while cur <= d1:
        dates.append(cur.isoformat())
        cur += td(days=1)

    # Aggregate by date
    by_date: dict[str, dict] = {d: {"date": d, "total_spend": 0.0, "by_category": {}} for d in dates}
    for r in rows:
        dt = r["date"]
        if dt not in by_date:
            continue
        cat = r["category"] or "Other"
        spend = round(float(r["total_spend"] or 0), 2)
        by_date[dt]["by_category"][cat] = spend
        by_date[dt]["total_spend"] = round(by_date[dt]["total_spend"] + spend, 2)

    return list(by_date.values())


# ══════════════════════════════════════════════════════════════════════════════
# Investment Portfolio (Track A-I)
# ══════════════════════════════════════════════════════════════════════════════

def _slugify(text: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _latest_price_row(conn: sqlite3.Connection, ticker: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        """SELECT date, close_price_eur FROM price_history
           WHERE ticker = ? ORDER BY date DESC LIMIT 1""",
        (ticker,),
    ).fetchone()


def _price_on_or_before(conn: sqlite3.Connection, ticker: str, on_date: str) -> Optional[float]:
    row = conn.execute(
        """SELECT close_price_eur FROM price_history
           WHERE ticker = ? AND date <= ?
           ORDER BY date DESC LIMIT 1""",
        (ticker, on_date),
    ).fetchone()
    return row["close_price_eur"] if row else None


def _upsert_manual_price(conn: sqlite3.Connection, ticker: str, on_date: str, price_eur: float) -> None:
    """Write a per-unit EUR price with source='manual' (real estate, pensions…)."""
    conn.execute(
        """INSERT INTO price_history (ticker, date, close_price, close_price_eur, currency, fx_rate, source)
           VALUES (?, ?, ?, ?, 'EUR', 1.0, 'manual')
           ON CONFLICT(ticker, date) DO UPDATE SET
               close_price = excluded.close_price,
               close_price_eur = excluded.close_price_eur,
               currency = 'EUR', fx_rate = 1.0, source = 'manual',
               fetched_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')""",
        (ticker, on_date, price_eur, price_eur),
    )
    conn.commit()


def _holding_row_to_out(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    total_portfolio_value: Optional[float] = None,
) -> HoldingOut:
    """Enrich a raw holdings row with live-computed price/pnl fields."""
    ticker = row["ticker"]
    qty = row["quantity"]
    cost_basis = row["cost_basis_eur"]

    latest = _latest_price_row(conn, ticker)
    current_price = latest["close_price_eur"] if latest else None
    price_as_of = latest["date"] if latest else None
    market_value = current_price * qty if current_price is not None else None

    # Day change: latest vs previous available close
    day_change_eur = None
    day_change_pct = None
    if latest:
        prev = conn.execute(
            """SELECT close_price_eur FROM price_history
               WHERE ticker = ? AND date < ?
               ORDER BY date DESC LIMIT 1""",
            (ticker, latest["date"]),
        ).fetchone()
        if prev and prev["close_price_eur"]:
            prev_price = prev["close_price_eur"]
            day_change_eur = (current_price - prev_price) * qty
            day_change_pct = (current_price / prev_price - 1.0) * 100.0

    # YTD change
    ytd_change_pct = None
    if latest:
        year_start = latest["date"][:4] + "-01-01"
        ytd_row = conn.execute(
            """SELECT close_price_eur FROM price_history
               WHERE ticker = ? AND date >= ?
               ORDER BY date ASC LIMIT 1""",
            (ticker, year_start),
        ).fetchone()
        if ytd_row and ytd_row["close_price_eur"]:
            ytd_change_pct = (current_price / ytd_row["close_price_eur"] - 1.0) * 100.0

    unrealized_pnl_eur = None
    unrealized_pnl_pct = None
    if market_value is not None and cost_basis is not None and cost_basis > 0:
        unrealized_pnl_eur = market_value - cost_basis
        unrealized_pnl_pct = (market_value / cost_basis - 1.0) * 100.0

    allocation_pct = None
    if total_portfolio_value and total_portfolio_value > 0 and market_value is not None:
        allocation_pct = market_value / total_portfolio_value * 100.0

    return HoldingOut(
        id=row["id"],
        account=row["account"],
        ticker=ticker,
        isin=row["isin"] if "isin" in row.keys() else None,
        name=row["name"],
        asset_class=row["asset_class"],
        currency=row["currency"],
        quantity=qty,
        cost_basis_eur=cost_basis,
        first_bought_at=row["first_bought_at"],
        notes=row["notes"],
        is_active=bool(row["is_active"]),
        pricing_mode=(row["pricing_mode"] if "pricing_mode" in row.keys() else None) or "market",
        current_price_eur=current_price,
        market_value_eur=market_value,
        unrealized_pnl_eur=unrealized_pnl_eur,
        unrealized_pnl_pct=unrealized_pnl_pct,
        day_change_eur=day_change_eur,
        day_change_pct=day_change_pct,
        ytd_change_pct=ytd_change_pct,
        price_as_of=price_as_of,
        allocation_pct=allocation_pct,
    )


def _probe_yf_ticker(ticker: str) -> Optional[str]:
    """Return the date (ISO) of the most recent close yfinance has for ticker,
    or None if the listing has no usable data. Used to avoid picking an
    exchange listing Yahoo doesn't actually cover (thin German secondary
    listings were silently never getting prices)."""
    try:
        import yfinance as yf
        hist = yf.Ticker(ticker).history(period="1mo", auto_adjust=False)
        if hist.empty:
            return None
        return hist.index[-1].date().isoformat()
    except Exception:
        return None


@router.get("/portfolio/isin-lookup", response_model=IsinLookupResult)
def isin_lookup(isin: str = Query(..., min_length=12, max_length=12)):
    """Resolve an ISIN to yfinance-compatible ticker candidates via OpenFIGI (free, no key).

    Each candidate is probed against yfinance so listings with real price data
    rank first — an exchange Yahoo doesn't cover would otherwise never update.
    """
    import re
    import requests
    from concurrent.futures import ThreadPoolExecutor

    isin_up = isin.upper().strip()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin_up):
        raise HTTPException(status_code=400, detail="Invalid ISIN format")

    try:
        resp = requests.post(
            "https://api.openfigi.com/v3/mapping",
            json=[{"idType": "ID_ISIN", "idValue": isin_up}],
            headers={"Content-Type": "application/json"},
            timeout=8,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"OpenFIGI request failed: {e}") from e

    candidates: list[IsinCandidate] = []
    if data and isinstance(data, list) and data[0].get("data"):
        # Preferred exchange codes → yfinance suffix map (major EU + US)
        EXCHANGE_MAP = {
            "GY": ".DE", "GR": ".DE", "GF": ".F", "GM": ".MU", "GD": ".DU",  # Germany
            "SW": ".SW",  # Switzerland
            "SM": ".MC", "SQ": ".MC",  # Spain
            "IX": ".IR",  # Ireland
            "FP": ".PA",  # Paris (Euronext)
            "NA": ".AS",  # Amsterdam
            "BB": ".BR",  # Brussels
            "IM": ".MI",  # Milan
            "LN": ".L",   # London
            "PL": ".LS",  # Lisbon
            "US": "",     # US → no suffix
            "UN": "",     # NYSE
            "UW": "",     # Nasdaq
            "UP": "",
        }
        for item in data[0]["data"]:
            ticker = item.get("ticker")
            if not ticker:
                continue
            exch = item.get("exchCode")
            suffix = EXCHANGE_MAP.get(exch)
            if suffix is None:
                continue  # unknown exchange — skip so we don't send junk to yfinance
            yf_ticker = f"{ticker}{suffix}"
            candidates.append(IsinCandidate(
                ticker=yf_ticker,
                name=item.get("name") or item.get("securityDescription"),
                exchange=item.get("exchCode"),
                exchange_code=exch,
                currency=item.get("currency"),
            ))

        # Deduplicate identical yfinance symbols (several MIC codes map to one suffix)
        seen: set[str] = set()
        candidates = [c for c in candidates if not (c.ticker in seen or seen.add(c.ticker))]

        # Probe up to 8 listings in parallel so we know which ones Yahoo covers.
        # If yfinance itself is missing, leave has_data = None (unknown) rather
        # than falsely flagging every listing as dataless.
        try:
            import yfinance  # noqa: F401
            yf_available = True
        except ImportError:
            yf_available = False
        if yf_available:
            to_probe = candidates[:8]
            with ThreadPoolExecutor(max_workers=8) as pool:
                dates = list(pool.map(lambda c: _probe_yf_ticker(c.ticker), to_probe))
            for c, d in zip(to_probe, dates):
                c.has_data = d is not None
                c.last_close_date = d

        # Rank: listings with real price data first, then EUR-quoted, then XETRA
        def _rank(c: IsinCandidate) -> tuple:
            data = 0 if c.has_data else 1
            eur = 0 if (c.currency or "").upper() == "EUR" else 1
            de = 0 if c.exchange_code in ("GY", "GR") else 1
            return (data, eur, de)
        candidates.sort(key=_rank)

    # Mutual funds often have no exchange listing at all, but Yahoo carries
    # their NAV series under the raw ISIN as the symbol — offer that too.
    try:
        import yfinance  # noqa: F401
        if not any(c.has_data for c in candidates):
            d = _probe_yf_ticker(isin_up)
            if d is not None:
                candidates.insert(0, IsinCandidate(
                    ticker=isin_up,
                    name="Yahoo fund NAV (ISIN as symbol)",
                    exchange="FUND",
                    exchange_code="FUND",
                    currency=None,
                    has_data=True,
                    last_close_date=d,
                ))
    except ImportError:
        pass

    return IsinLookupResult(isin=isin_up, candidates=candidates)


@router.get("/portfolio/holdings", response_model=list[HoldingOut])
def list_holdings(
    conn: DB,
    account: Optional[str] = Query(None),
    asset_class: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
):
    where = []
    params: list = []
    if not include_inactive:
        where.append("is_active = 1")
    if account:
        where.append("account = ?")
        params.append(account)
    if asset_class:
        where.append("asset_class = ?")
        params.append(asset_class)
    sql = "SELECT * FROM holdings"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY name"

    rows = conn.execute(sql, params).fetchall()

    # Compute total once so allocation_pct is stable across the list
    enriched_prelim = [_holding_row_to_out(conn, r) for r in rows]
    total = sum((h.market_value_eur or 0.0) for h in enriched_prelim)

    return [_holding_row_to_out(conn, r, total) for r in rows]


@router.post("/portfolio/holdings", response_model=HoldingOut, status_code=201)
def create_holding(body: HoldingCreate, conn: DB):
    holding_id = f"{_slugify(body.account)}-{_slugify(body.ticker)}"
    existing = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()

    if existing and existing["is_active"]:
        raise HTTPException(
            status_code=409,
            detail=(
                f"You already hold {body.ticker.upper()} in {body.account} — "
                f'use "Buy more" on that holding instead of adding it again.'
            ),
        )

    if existing:
        # Same account+ticker was fully sold before (is_active=0). The id is a
        # deterministic slug, so re-adding it means reviving that row rather
        # than inserting a second one under the same primary key.
        conn.execute(
            """UPDATE holdings SET isin = ?, name = ?, asset_class = ?, currency = ?,
                     quantity = ?, cost_basis_eur = ?, first_bought_at = ?, notes = ?,
                     is_active = 1, pricing_mode = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE id = ?""",
            (body.isin.upper() if body.isin else None, body.name, body.asset_class,
             body.currency.upper(), body.quantity, body.cost_basis_eur,
             body.first_bought_at, body.notes, body.pricing_mode, holding_id),
        )
    else:
        conn.execute(
            """INSERT INTO holdings (id, account, ticker, isin, name, asset_class, currency,
                                     quantity, cost_basis_eur, first_bought_at, notes, pricing_mode)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (holding_id, body.account, body.ticker.upper(),
             body.isin.upper() if body.isin else None,
             body.name, body.asset_class,
             body.currency.upper(), body.quantity, body.cost_basis_eur,
             body.first_bought_at, body.notes, body.pricing_mode),
        )
    conn.commit()

    if body.pricing_mode == "manual":
        # No market data — record the user-supplied value as today's price
        if body.current_value_eur:
            _upsert_manual_price(conn, body.ticker.upper(), date.today().isoformat(),
                                 body.current_value_eur / body.quantity)
    else:
        # Fetch today's price synchronously so the holding shows a real value
        # immediately, rather than waiting for the nightly price_sync cron.
        # Best-effort: a slow/failed yfinance call never blocks holding creation.
        from domains.money.price_sync import sync_price_now
        sync_price_now(conn, body.ticker.upper(), body.currency.upper())

    row = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    return _holding_row_to_out(conn, row)


@router.patch("/portfolio/holdings/{holding_id}", response_model=HoldingOut)
def patch_holding(holding_id: str, body: HoldingPatch, conn: DB):
    existing = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Holding not found")

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _holding_row_to_out(conn, existing)

    if "is_active" in fields:
        fields["is_active"] = 1 if fields["is_active"] else 0
    if "ticker" in fields and fields["ticker"]:
        fields["ticker"] = fields["ticker"].upper()
    if "isin" in fields and fields["isin"]:
        fields["isin"] = fields["isin"].upper()

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [holding_id]
    conn.execute(
        f"UPDATE holdings SET {set_clause}, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
        params,
    )
    conn.commit()

    # Ticker changed (e.g. switching a dead listing to one Yahoo covers) —
    # fetch a price for the new symbol right away so the value doesn't blank
    # out until the nightly sync. Best-effort, never blocks the edit.
    new_ticker = fields.get("ticker")
    if new_ticker and new_ticker != existing["ticker"]:
        mode = (existing["pricing_mode"] if "pricing_mode" in existing.keys() else None) or "market"
        if mode == "market":
            from domains.money.price_sync import sync_price_now
            sync_price_now(conn, new_ticker, existing["currency"])

    row = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    return _holding_row_to_out(conn, row)


@router.post("/portfolio/holdings/{holding_id}/value", response_model=HoldingOut)
def set_holding_value(holding_id: str, body: ManualValueBody, conn: DB):
    """Set the current total value of a manually-priced holding (real estate,
    pension, unlisted fund). Stored as a price point so history charts work."""
    row = conn.execute(
        "SELECT * FROM holdings WHERE id = ? AND is_active = 1", (holding_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Holding not found")
    mode = (row["pricing_mode"] if "pricing_mode" in row.keys() else None) or "market"
    if mode != "manual":
        raise HTTPException(status_code=400, detail="Holding is market-priced — its value comes from yfinance")

    on_date = body.date or date.today().isoformat()
    _upsert_manual_price(conn, row["ticker"], on_date, body.value_eur / row["quantity"])
    return _holding_row_to_out(conn, row)


@router.get("/portfolio/export")
def export_portfolio(conn: DB):
    """Download all positions + cash accounts as CSV — full enriched view
    (price, value, P&L, allocation) for offline analysis."""
    holding_rows = conn.execute(
        "SELECT * FROM holdings WHERE is_active = 1 ORDER BY name"
    ).fetchall()
    prelim = [_holding_row_to_out(conn, r) for r in holding_rows]
    total_value = sum((h.market_value_eur or 0.0) for h in prelim)
    holdings = [_holding_row_to_out(conn, r, total_value) for r in holding_rows]
    liquid = _compute_liquid_accounts(conn)

    # Active DCA plans per holding: a holding can have several (e.g. weekly +
    # monthly top-up) — amounts are summed, cadences/accounts joined, and the
    # soonest execution date shown.
    dca: dict[str, dict] = {}
    for p in conn.execute(
        """SELECT holding_id, source_account, amount_eur, cadence, next_execution_date
           FROM investment_plans WHERE is_active = 1"""
    ).fetchall():
        d = dca.setdefault(p["holding_id"], {
            "amount": 0.0, "cadences": [], "sources": [], "next": None})
        d["amount"] += p["amount_eur"]
        if p["cadence"] not in d["cadences"]:
            d["cadences"].append(p["cadence"])
        if p["source_account"] not in d["sources"]:
            d["sources"].append(p["source_account"])
        if d["next"] is None or p["next_execution_date"] < d["next"]:
            d["next"] = p["next_execution_date"]

    def generate():
        buf = io.StringIO()
        writer = _csv.writer(buf)
        writer.writerow([
            "type", "account", "ticker", "isin", "name", "asset_class", "currency",
            "pricing_mode", "quantity", "cost_basis_eur", "current_price_eur",
            "market_value_eur", "unrealized_pnl_eur", "unrealized_pnl_pct",
            "day_change_pct", "ytd_change_pct", "allocation_pct", "price_as_of",
            "first_bought_at", "notes",
            "dca_cadence", "dca_amount_eur", "dca_source_account", "dca_next_execution",
        ])
        for h in holdings:
            plan = dca.get(h.id)
            writer.writerow([
                "position", h.account, h.ticker, h.isin or "", h.name, h.asset_class,
                h.currency, h.pricing_mode, h.quantity,
                _fmt4(h.cost_basis_eur), _fmt4(h.current_price_eur),
                _fmt4(h.market_value_eur), _fmt4(h.unrealized_pnl_eur),
                _fmt4(h.unrealized_pnl_pct), _fmt4(h.day_change_pct),
                _fmt4(h.ytd_change_pct), _fmt4(h.allocation_pct),
                h.price_as_of or "", h.first_bought_at or "", h.notes or "",
                "+".join(plan["cadences"]) if plan else "",
                f"{plan['amount']:.2f}" if plan else "",
                "+".join(plan["sources"]) if plan else "",
                (plan["next"] or "") if plan else "",
            ])
        for a in liquid:
            writer.writerow([
                "cash", a.name, "", "", a.name, "cash", "EUR", "", "", "",
                "", f"{a.balance:.2f}", "", "", "", "", "", "", "", a.account_type,
                "", "", "", "",
            ])
        total_cash = sum(a.balance for a in liquid)
        pad = [""] * 4
        writer.writerow([])
        writer.writerow(["total", "", "", "", "Investments", "", "EUR", "", "", "",
                         "", f"{total_value:.2f}", "", "", "", "", "", "", "", ""] + pad)
        writer.writerow(["total", "", "", "", "Cash & liquid", "", "EUR", "", "", "",
                         "", f"{total_cash:.2f}", "", "", "", "", "", "", "", ""] + pad)
        writer.writerow(["total", "", "", "", "Net worth", "", "EUR", "", "", "",
                         "", f"{total_value + total_cash:.2f}", "", "", "", "", "", "", "", ""] + pad)
        # Monthly DCA commitment across all active plans, normalised to €/month
        monthly_factor = {"weekly": 52 / 12, "biweekly": 26 / 12, "monthly": 1.0,
                          "quarterly": 1 / 3, "yearly": 1 / 12}
        monthly_dca = sum(
            p["amount_eur"] * monthly_factor.get(p["cadence"], 1.0)
            for p in conn.execute(
                "SELECT amount_eur, cadence FROM investment_plans WHERE is_active = 1"
            ).fetchall()
        )
        writer.writerow(["total", "", "", "", "DCA commitment (per month)", "", "EUR", "", "", "",
                         "", f"{monthly_dca:.2f}", "", "", "", "", "", "", "", ""] + pad)
        # Completed sales: quantity/price/proceeds map onto the position
        # columns; realized P&L sits in the pnl columns, sale date in price_as_of.
        try:
            sold = conn.execute(
                """SELECT * FROM realized_trades ORDER BY date DESC, id DESC"""
            ).fetchall()
        except sqlite3.OperationalError:
            sold = []
        realized_sum = 0.0
        for s in sold:
            realized_sum += s["realized_pnl_eur"] or 0.0
            pnl_pct = (
                (s["proceeds_eur"] / s["cost_basis_sold_eur"] - 1.0) * 100.0
                if s["cost_basis_sold_eur"] else None
            )
            writer.writerow([
                "realized_sale", s["account"], s["ticker"], "", s["name"], "", "EUR",
                "", s["quantity"], _fmt4(s["cost_basis_sold_eur"]), _fmt4(s["price_eur"]),
                _fmt4(s["proceeds_eur"]), _fmt4(s["realized_pnl_eur"]), _fmt4(pnl_pct),
                "", "", "", s["date"], "", "",
            ] + pad)
        if sold:
            writer.writerow(["total", "", "", "", "Realized P&L (all time)", "", "EUR", "", "", "",
                             "", f"{realized_sum:.2f}", "", "", "", "", "", "", "", ""] + pad)
        yield buf.getvalue()

    filename = f"portfolio_{date.today().isoformat()}.csv"
    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _fmt4(v: Optional[float]) -> str:
    return f"{v:.4f}" if v is not None else ""


@router.post("/portfolio/holdings/{holding_id}/sell", response_model=SellResult)
def sell_holding(holding_id: str, body: SellHoldingBody, conn: DB):
    """Sell part or all of a holding: reduces quantity (deactivates at zero)
    and books the proceeds as a Finance transaction into `to_account`."""
    row = conn.execute(
        "SELECT * FROM holdings WHERE id = ? AND is_active = 1", (holding_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Holding not found")

    qty_held = row["quantity"]
    qty = min(body.quantity, qty_held) if body.quantity is not None else qty_held
    if qty <= 0:
        raise HTTPException(status_code=400, detail="Nothing to sell")

    price = body.price_eur
    if price is None:
        latest = _latest_price_row(conn, row["ticker"])
        if latest is None or not latest["close_price_eur"]:
            raise HTTPException(
                status_code=400,
                detail="No cached price for this ticker — pass price_eur explicitly",
            )
        price = latest["close_price_eur"]

    fee = body.fee_eur or 0.0
    gross = round(qty * price, 2)
    proceeds = round(gross - fee, 2)  # net of fee — what actually lands in the account
    sell_date = body.date or date.today().isoformat()
    txn_id = "local-" + str(uuid.uuid4())
    txn_type = classify("Finance")
    fee_note = f" (net of €{fee:.2f} fee)" if fee else ""

    conn.execute(
        """INSERT INTO transactions
             (id, source, notion_id, date, name, amount, account, category,
              subcategory, transaction_type, notes, source_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            txn_id, "local", None, sell_date,
            f"Sell {row['ticker']} × {qty:g}",
            proceeds, body.to_account, "Finance", None, txn_type,
            body.notes or f"Sold {qty:g} × {row['name']} @ {price:.2f} €{fee_note}",
            None,
        ),
    )

    # Record the realized gain/loss before the cost basis is pro-rated away —
    # once the holding closes this is the only trace of how the trade went.
    cost_sold = None
    realized = None
    if row["cost_basis_eur"] is not None and qty_held > 0:
        cost_sold = round(row["cost_basis_eur"] * qty / qty_held, 2)
        realized = round(proceeds - cost_sold, 2)
    conn.execute(
        """INSERT INTO realized_trades
             (holding_id, ticker, name, account, date, quantity, price_eur,
              proceeds_eur, cost_basis_sold_eur, realized_pnl_eur, transaction_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (holding_id, row["ticker"], row["name"], row["account"], sell_date,
         qty, price, proceeds, cost_sold, realized, txn_id),
    )

    new_qty = qty_held - qty
    if new_qty <= 1e-9:
        conn.execute(
            """UPDATE holdings SET quantity = 0, is_active = 0,
                     updated_at = datetime('now') WHERE id = ?""",
            (holding_id,),
        )
    else:
        new_cb = None
        if row["cost_basis_eur"] is not None and qty_held > 0:
            new_cb = round(row["cost_basis_eur"] * new_qty / qty_held, 2)
        conn.execute(
            """UPDATE holdings SET quantity = ?, cost_basis_eur = ?,
                     updated_at = datetime('now') WHERE id = ?""",
            (new_qty, new_cb, holding_id),
        )
    conn.commit()

    updated = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    return SellResult(
        holding=_holding_row_to_out(conn, updated),
        transaction_id=txn_id,
        quantity_sold=qty,
        price_eur=price,
        fee_eur=fee,
        proceeds_eur=proceeds,
        realized_pnl_eur=realized,
    )


@router.post("/portfolio/holdings/{holding_id}/buy", response_model=BuyResult)
def buy_holding(holding_id: str, body: BuyHoldingBody, conn: DB):
    """Add to a holding — the DCA counterpart to /sell. Increases quantity,
    recomputes cost_basis_eur as a weighted average (old total cost + new
    cost), and books the purchase as a Finance transaction debiting
    `from_account`. This is the ongoing way to keep an average buy-in price
    accurate as you add to a position over time."""
    row = conn.execute(
        "SELECT * FROM holdings WHERE id = ? AND is_active = 1", (holding_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Holding not found")

    price = body.price_eur
    if price is None:
        from domains.money.price_sync import sync_price_now
        price = sync_price_now(conn, row["ticker"], row["currency"])
        if price is None:
            latest = _latest_price_row(conn, row["ticker"])
            price = latest["close_price_eur"] if latest else None
        if price is None:
            raise HTTPException(
                status_code=400,
                detail="No live or cached price for this ticker — pass price_eur explicitly",
            )

    fee = body.fee_eur or 0.0
    gross = round(body.quantity * price, 2)
    cost = round(gross + fee, 2)  # total debited — the fee is part of what you paid to own this
    buy_date = body.date or date.today().isoformat()
    txn_id = "local-" + str(uuid.uuid4())
    txn_type = classify("Finance")
    fee_note = f" (incl. €{fee:.2f} fee)" if fee else ""

    conn.execute(
        """INSERT INTO transactions
             (id, source, notion_id, date, name, amount, account, category,
              subcategory, transaction_type, notes, source_id)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            txn_id, "local", None, buy_date,
            f"Buy {row['ticker']} × {body.quantity:g}",
            -cost, body.from_account, "Finance", None, txn_type,
            body.notes or f"Bought {body.quantity:g} × {row['name']} @ {price:.2f} €{fee_note}",
            None,
        ),
    )

    old_qty = row["quantity"]
    old_cost_basis = row["cost_basis_eur"] or 0.0
    new_qty = old_qty + body.quantity
    # Fee folds into cost basis — the average buy-in price correctly reflects
    # what you actually paid per unit, not just the market price.
    new_cost_basis = round(old_cost_basis + cost, 2)

    conn.execute(
        """UPDATE holdings SET quantity = ?, cost_basis_eur = ?,
                 updated_at = datetime('now') WHERE id = ?""",
        (new_qty, new_cost_basis, holding_id),
    )
    conn.commit()

    updated = conn.execute("SELECT * FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    return BuyResult(
        holding=_holding_row_to_out(conn, updated),
        transaction_id=txn_id,
        quantity_bought=body.quantity,
        price_eur=price,
        fee_eur=fee,
        cost_eur=cost,
    )


@router.delete("/portfolio/holdings/{holding_id}")
def delete_holding(holding_id: str, conn: DB):
    """Soft-close: set is_active = 0. Keeps historical snapshots intact."""
    existing = conn.execute("SELECT id FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Holding not found")
    conn.execute("UPDATE holdings SET is_active = 0 WHERE id = ?", (holding_id,))
    conn.commit()
    return {"ok": True, "id": holding_id}


@router.get("/portfolio/realized", response_model=list[RealizedTradeOut])
def list_realized_trades(conn: DB, limit: int = Query(100, le=500)):
    """Completed sales, newest first — the gains/losses locked in on exit."""
    try:
        rows = conn.execute(
            """SELECT id, holding_id, ticker, name, account, date, quantity,
                      price_eur, proceeds_eur, cost_basis_sold_eur, realized_pnl_eur
               FROM realized_trades ORDER BY date DESC, id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []  # table not migrated yet
    return [RealizedTradeOut(**dict(r)) for r in rows]


def _realized_totals(conn: sqlite3.Connection) -> tuple[float, float]:
    """(all-time, current-year) realized P&L across sales with known cost basis."""
    year_start = f"{date.today().year}-01-01"
    try:
        row = conn.execute(
            """SELECT COALESCE(SUM(realized_pnl_eur), 0) AS total,
                      COALESCE(SUM(CASE WHEN date >= ? THEN realized_pnl_eur END), 0) AS ytd
               FROM realized_trades WHERE realized_pnl_eur IS NOT NULL""",
            (year_start,),
        ).fetchone()
    except sqlite3.OperationalError:
        return 0.0, 0.0  # table not migrated yet
    return row["total"], row["ytd"]


@router.get("/portfolio/overview", response_model=PortfolioOverview)
def portfolio_overview(conn: DB):
    """Full investor dashboard payload."""
    holding_rows = conn.execute("SELECT * FROM holdings WHERE is_active = 1 ORDER BY name").fetchall()
    enriched_prelim = [_holding_row_to_out(conn, r) for r in holding_rows]
    total_value = sum((h.market_value_eur or 0.0) for h in enriched_prelim)

    # Rebuild with allocation now that total is known
    holdings = [_holding_row_to_out(conn, r, total_value) for r in holding_rows]

    # Aggregate totals
    total_cost_basis = sum((h.cost_basis_eur or 0.0) for h in holdings if h.cost_basis_eur)
    # Money in: what was paid, with unknown-cost holdings at market value (no
    # invented gain) — the same rule as the history chart's invested line.
    # Unpriced holdings are left out of both sides, so a missing price isn't a loss.
    invested_now = sum(
        (h.cost_basis_eur if h.cost_basis_eur else h.market_value_eur)
        for h in holdings if h.market_value_eur is not None
    )
    total_pnl = total_value - invested_now if invested_now > 0 else 0.0
    total_pnl_pct = (total_value / invested_now - 1.0) * 100.0 if invested_now > 0 else 0.0

    day_change = sum((h.day_change_eur or 0.0) for h in holdings)
    prev_value = total_value - day_change
    day_change_pct = (day_change / prev_value * 100.0) if prev_value > 0 else 0.0

    # YTD change via snapshot on first day of current year (or fallback)
    if holdings:
        as_of = max((h.price_as_of for h in holdings if h.price_as_of), default=None) or date.today().isoformat()
    else:
        as_of = date.today().isoformat()

    # This year's growth, not this year's change in value: money added since the
    # first snapshot of the year is a contribution, not a gain.
    ytd_start = as_of[:4] + "-01-01"
    start_points = invested.by_date(conn, ytd_start)
    ytd_pnl = ytd_pnl_pct = contributed_ytd = 0.0
    ytd_since = None
    if start_points:
        ytd_since = min(start_points)
        start_worth, start_invested = start_points[ytd_since]
        contributed_ytd = invested_now - start_invested
        ytd_pnl = (total_value - invested_now) - (start_worth - start_invested)
        # Modified Dietz: money added during the period counts at half weight
        base = start_worth + contributed_ytd / 2
        ytd_pnl_pct = ytd_pnl / base * 100.0 if base > 0 else 0.0

    def _slice(bucket_fn, holdings_list):
        totals: dict[str, float] = {}
        for h in holdings_list:
            if h.market_value_eur is None:
                continue
            key = bucket_fn(h)
            totals[key] = totals.get(key, 0.0) + h.market_value_eur
        return sorted(
            [AllocationSlice(label=k, value_eur=round(v, 2),
                             pct=round(v / total_value * 100.0, 2) if total_value > 0 else 0.0)
             for k, v in totals.items()],
            key=lambda s: s.value_eur, reverse=True,
        )

    alloc_class = _slice(lambda h: h.asset_class, holdings)
    alloc_account = _slice(lambda h: h.account, holdings)
    alloc_currency = _slice(lambda h: h.currency, holdings)

    # Movers today
    movers = [h for h in holdings if h.day_change_pct is not None]
    up = sorted([h for h in movers if h.day_change_pct > 0],
                key=lambda h: h.day_change_pct, reverse=True)[:3]
    down = sorted([h for h in movers if h.day_change_pct < 0],
                  key=lambda h: h.day_change_pct)[:3]

    def _mover(h: HoldingOut) -> MoverOut:
        return MoverOut(
            holding_id=h.id, ticker=h.ticker, name=h.name,
            day_change_eur=round(h.day_change_eur or 0.0, 2),
            day_change_pct=round(h.day_change_pct or 0.0, 2),
        )

    top_holdings = sorted(
        [h for h in holdings if h.market_value_eur is not None],
        key=lambda h: h.market_value_eur or 0.0, reverse=True,
    )[:5]

    # Liquid accounts (from transactions, unchanged logic)
    liquid = _compute_liquid_accounts(conn)
    total_liquid = sum(a.balance for a in liquid)
    realized_total, realized_ytd = _realized_totals(conn)

    return PortfolioOverview(
        as_of=as_of,
        total_value_eur=round(total_value, 2),
        total_cost_basis_eur=round(total_cost_basis, 2),
        total_pnl_eur=round(total_pnl, 2),
        total_pnl_pct=round(total_pnl_pct, 2),
        day_change_eur=round(day_change, 2),
        day_change_pct=round(day_change_pct, 2),
        ytd_pnl_eur=round(ytd_pnl, 2),
        ytd_pnl_pct=round(ytd_pnl_pct, 2),
        ytd_since=ytd_since,
        invested_eur=round(invested_now, 2),
        contributed_ytd_eur=round(contributed_ytd, 2),
        allocation_by_class=alloc_class,
        allocation_by_account=alloc_account,
        allocation_by_currency=alloc_currency,
        top_movers_up=[_mover(h) for h in up],
        top_movers_down=[_mover(h) for h in down],
        top_holdings=top_holdings,
        holdings_count=len(holdings),
        liquid_accounts=liquid,
        total_liquid_eur=round(total_liquid, 2),
        total_net_worth_eur=round(total_value + total_liquid, 2),
        realized_pnl_total_eur=round(realized_total, 2),
        realized_pnl_ytd_eur=round(realized_ytd, 2),
    )


def _compute_liquid_accounts(conn: sqlite3.Connection) -> list[AccountBalance]:
    """Return non-investment accounts using the existing Account Setup + tx sum logic."""
    account_rows = conn.execute(
        """SELECT DISTINCT account FROM transactions
           WHERE account IS NOT NULL AND deleted_at IS NULL"""
    ).fetchall()

    types = _account_types(conn)
    out: list[AccountBalance] = []
    for ar in account_rows:
        acct = ar["account"]
        if _is_investment_type(types.get(acct, "Unknown")):
            continue  # investment accounts are now covered by holdings

        setup = conn.execute(
            """SELECT amount, date FROM transactions
               WHERE account=? AND category='Account Setup' AND deleted_at IS NULL
               ORDER BY date DESC LIMIT 1""",
            (acct,),
        ).fetchone()
        if setup:
            balance = setup["amount"] + conn.execute(
                """SELECT COALESCE(SUM(amount), 0) as net FROM transactions
                   WHERE account=? AND date > ? AND category != 'Account Setup' AND deleted_at IS NULL""",
                (acct, setup["date"]),
            ).fetchone()["net"]
        else:
            balance = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) as net FROM transactions
                   WHERE account=? AND category != 'Account Setup' AND deleted_at IS NULL""",
                (acct,),
            ).fetchone()["net"]

        acct_type = types.get(acct, "Unknown")
        out.append(AccountBalance(name=acct, balance=round(balance, 2), account_type=acct_type))

    out.sort(key=lambda a: a.balance, reverse=True)
    return out


@router.get("/portfolio/history", response_model=list[PortfolioHistoryPoint])
def portfolio_history(
    conn: DB,
    range: str = Query("1Y", pattern="^(1M|3M|YTD|1Y|ALL)$"),
):
    """Time series of total portfolio value from holding_snapshots."""
    from datetime import timedelta

    today = date.today()
    if range == "1M":
        cutoff = (today - timedelta(days=31)).isoformat()
    elif range == "3M":
        cutoff = (today - timedelta(days=92)).isoformat()
    elif range == "YTD":
        cutoff = f"{today.year}-01-01"
    elif range == "1Y":
        cutoff = (today - timedelta(days=366)).isoformat()
    else:
        cutoff = "1900-01-01"

    # Money in = units held that day × average cost paid (domains/money/invested.py),
    # so the gap to the value line is market growth, not new contributions.
    points = invested.by_date(conn, cutoff)
    return [
        PortfolioHistoryPoint(date=d, total_value_eur=w, invested_eur=inv)
        for d, (w, inv) in sorted(points.items())
    ]


@router.get("/portfolio/holding/{holding_id}/history", response_model=list[HoldingHistoryPoint])
def holding_history(
    holding_id: str,
    conn: DB,
    range: str = Query("1Y", pattern="^(1M|3M|YTD|1Y|ALL)$"),
):
    """Time series for a single position."""
    from datetime import timedelta

    existing = conn.execute("SELECT id FROM holdings WHERE id = ?", (holding_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Holding not found")

    today = date.today()
    if range == "1M":
        cutoff = (today - timedelta(days=31)).isoformat()
    elif range == "3M":
        cutoff = (today - timedelta(days=92)).isoformat()
    elif range == "YTD":
        cutoff = f"{today.year}-01-01"
    elif range == "1Y":
        cutoff = (today - timedelta(days=366)).isoformat()
    else:
        cutoff = "1900-01-01"

    rows = conn.execute(
        """SELECT date, quantity, price_eur, value_eur FROM holding_snapshots
           WHERE holding_id = ? AND date >= ? ORDER BY date""",
        (holding_id, cutoff),
    ).fetchall()

    return [
        HoldingHistoryPoint(
            date=r["date"],
            quantity=r["quantity"],
            price_eur=round(r["price_eur"], 4),
            value_eur=round(r["value_eur"], 2),
        )
        for r in rows
    ]


# ── Recurring Investment Plans (DCA) ─────────────────────────────────────────

_MONTHLY_FACTOR = {
    "weekly": 52.0 / 12.0,
    "biweekly": 26.0 / 12.0,
    "monthly": 1.0,
    "quarterly": 1.0 / 3.0,
    "yearly": 1.0 / 12.0,
}


def _plan_row_to_out(conn: sqlite3.Connection, row: sqlite3.Row) -> InvestmentPlanOut:
    holding = conn.execute(
        "SELECT ticker, name, account FROM holdings WHERE id = ?",
        (row["holding_id"],),
    ).fetchone()
    stats = conn.execute(
        """SELECT COUNT(*) AS n,
                  COALESCE(SUM(amount_eur), 0) AS total_amt,
                  COALESCE(SUM(quantity_added), 0) AS total_qty
             FROM investment_plan_executions
             WHERE plan_id = ? AND status = 'success'""",
        (row["id"],),
    ).fetchone()

    return InvestmentPlanOut(
        id=row["id"],
        holding_id=row["holding_id"],
        ticker=holding["ticker"] if holding else "",
        holding_name=holding["name"] if holding else "",
        holding_account=holding["account"] if holding else "",
        source_account=row["source_account"],
        amount_eur=row["amount_eur"],
        cadence=row["cadence"],
        day_of_month=row["day_of_month"],
        day_of_week=row["day_of_week"],
        start_date=row["start_date"],
        end_date=row["end_date"],
        next_execution_date=row["next_execution_date"],
        last_executed_at=row["last_executed_at"],
        is_active=bool(row["is_active"]),
        notes=row["notes"],
        total_contributed_eur=round(stats["total_amt"] or 0.0, 2),
        total_quantity_added=round(stats["total_qty"] or 0.0, 6),
        executions_count=stats["n"] or 0,
        monthly_equivalent_eur=round(row["amount_eur"] * _MONTHLY_FACTOR[row["cadence"]], 2),
    )


def _validate_plan_body(body: InvestmentPlanCreate) -> None:
    if body.cadence in ("weekly", "biweekly"):
        if body.day_of_week is None:
            raise HTTPException(status_code=400, detail="day_of_week required for weekly/biweekly")
    else:
        if body.day_of_month is None:
            raise HTTPException(status_code=400, detail="day_of_month required for monthly/quarterly/yearly")


@router.get("/portfolio/plans", response_model=list[InvestmentPlanOut])
def list_plans(conn: DB, include_inactive: bool = Query(False)):
    where = "" if include_inactive else " WHERE is_active = 1"
    rows = conn.execute(
        f"SELECT * FROM investment_plans{where} ORDER BY is_active DESC, next_execution_date"
    ).fetchall()
    return [_plan_row_to_out(conn, r) for r in rows]


@router.post("/portfolio/plans", response_model=InvestmentPlanOut, status_code=201)
def create_plan(body: InvestmentPlanCreate, conn: DB):
    _validate_plan_body(body)

    # Verify holding exists
    holding = conn.execute("SELECT id FROM holdings WHERE id = ?", (body.holding_id,)).fetchone()
    if not holding:
        raise HTTPException(status_code=404, detail="Holding not found")

    cur = conn.execute(
        """INSERT INTO investment_plans
             (holding_id, source_account, amount_eur, cadence,
              day_of_month, day_of_week, start_date, end_date,
              next_execution_date, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (body.holding_id, body.source_account, body.amount_eur, body.cadence,
         body.day_of_month, body.day_of_week, body.start_date, body.end_date,
         body.start_date, body.notes),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM investment_plans WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _plan_row_to_out(conn, row)


@router.patch("/portfolio/plans/{plan_id}", response_model=InvestmentPlanOut)
def patch_plan(plan_id: int, body: InvestmentPlanPatch, conn: DB):
    existing = conn.execute("SELECT * FROM investment_plans WHERE id = ?", (plan_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Plan not found")

    fields = body.model_dump(exclude_unset=True)
    if "is_active" in fields:
        fields["is_active"] = 1 if fields["is_active"] else 0
    if not fields:
        return _plan_row_to_out(conn, existing)

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    params = list(fields.values()) + [plan_id]
    conn.execute(
        f"UPDATE investment_plans SET {set_clause}, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
        params,
    )
    conn.commit()
    row = conn.execute("SELECT * FROM investment_plans WHERE id = ?", (plan_id,)).fetchone()
    return _plan_row_to_out(conn, row)


@router.delete("/portfolio/plans/{plan_id}")
def delete_plan(plan_id: int, conn: DB):
    """Hard delete — pause (PATCH is_active=false) is the reversible option.
    The execution log goes with the plan; booked ledger transactions remain."""
    existing = conn.execute("SELECT id FROM investment_plans WHERE id = ?", (plan_id,)).fetchone()
    if not existing:
        raise HTTPException(status_code=404, detail="Plan not found")
    conn.execute("DELETE FROM investment_plan_executions WHERE plan_id = ?", (plan_id,))
    conn.execute("DELETE FROM investment_plans WHERE id = ?", (plan_id,))
    conn.commit()
    return {"ok": True, "id": plan_id}


@router.get("/portfolio/plans/{plan_id}/executions", response_model=list[PlanExecutionOut])
def plan_executions(plan_id: int, conn: DB, limit: int = Query(100, le=500)):
    rows = conn.execute(
        """SELECT * FROM investment_plan_executions
             WHERE plan_id = ?
             ORDER BY execution_date DESC LIMIT ?""",
        (plan_id, limit),
    ).fetchall()
    return [PlanExecutionOut(**dict(r)) for r in rows]


@router.post("/portfolio/plans/run-due", response_model=PlanRunResult)
def run_due_plans(conn: DB, dry_run: bool = Query(False)):
    """Manual trigger: execute every plan whose next_execution_date has arrived.

    Called nightly by daily_sync.sh. Safe to run repeatedly — idempotent per (plan_id, execution_date).
    """
    from domains.money.plan_executor import run_due
    # Note: run_due opens its own connection; the caller's `conn` is only used
    # to return the final ledger. That's fine.
    run_due(dry_run=dry_run)
    # Fetch executions from the last 24h to summarise
    recent = conn.execute(
        """SELECT * FROM investment_plan_executions
             WHERE created_at >= datetime('now', '-1 day')
             ORDER BY created_at DESC LIMIT 100"""
    ).fetchall()
    return PlanRunResult(
        executed=[PlanExecutionOut(**dict(r)) for r in recent],
        dry_run=dry_run,
    )

