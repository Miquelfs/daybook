const BASE =
  (typeof window === "undefined"
    ? process.env.API_INTERNAL_URL
    : undefined) ??
  process.env.NEXT_PUBLIC_API_URL ??
  "http://localhost:8000";

// Mutations go through the Next.js API proxy to avoid CORS issues from the browser.
// Reads go directly to the backend (GET requests are not CORS-preflight blocked for simple requests).
const PROXY_BASE = typeof window === "undefined" ? BASE : "";

// FastAPI error bodies are {"detail": "..."} — surface that instead of a bare
// status code, since `detail` is often the only actionable part of the message
// (e.g. "You already hold AMZN in ... — use Buy more instead").
async function errorMessage(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (data && typeof data.detail === "string") return data.detail;
  } catch {
    // Body wasn't JSON — fall back to the generic message below.
  }
  return fallback;
}

async function get<T>(path: string): Promise<T> {
  // Timeout so one slow endpoint can never hang a server-rendered page.
  const res = await fetch(`${BASE}${path}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(12_000),
  });
  if (!res.ok) throw new Error(await errorMessage(res, `${res.status} ${path}`));
  return res.json();
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res, `POST ${path} failed ${res.status}`));
  return res.json();
}

async function patch<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res, `PATCH ${path} failed ${res.status}`));
  return res.json();
}

async function del(path: string): Promise<void> {
  const res = await fetch(`${BASE}${path}`, { method: "DELETE", cache: "no-store" });
  if (!res.ok) throw new Error(await errorMessage(res, `DELETE ${path} failed ${res.status}`));
}

// Proxy variants — mutations routed through Next.js /api/* to avoid browser CORS blocks.
async function proxyPost<T>(proxyPath: string, body: unknown): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${proxyPath}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res, `POST ${proxyPath} failed ${res.status}`));
  return res.json();
}

async function proxyPatch<T>(proxyPath: string, body: unknown): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${proxyPath}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res, `PATCH ${proxyPath} failed ${res.status}`));
  return res.json();
}

async function proxyPut<T>(proxyPath: string, body: unknown): Promise<T> {
  const res = await fetch(`${PROXY_BASE}${proxyPath}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res, `PUT ${proxyPath} failed ${res.status}`));
  return res.json();
}

async function proxyDel(proxyPath: string): Promise<void> {
  const res = await fetch(`${PROXY_BASE}${proxyPath}`, { method: "DELETE", cache: "no-store" });
  if (!res.ok) throw new Error(await errorMessage(res, `DELETE ${proxyPath} failed ${res.status}`));
}

// ── Types ─────────────────────────────────────────────────────────────────────

export type Transaction = {
  id: string;
  source: string;
  date: string;
  name: string;
  amount: number;        // raw sign: negative=expense, positive=income
  account: string | null;
  category: string | null;
  subcategory: string | null;
  transaction_type: string;
  notes: string | null;
  created_at: string;
  has_receipt?: boolean;   // a supermarket ticket is attached
  vehicle_id?: number | null;  // a car / scooter cost (Vehicles)
};

// ── Supermarket tickets (Groceries) ──────────────────────────────────────────

export const GROCERY_GROUPS = [
  "Fruit & veg", "Meat & fish", "Dairy & eggs", "Bakery", "Pantry",
  "Frozen & ready", "Sweets & snacks", "Drinks", "Household", "Personal care", "Other",
] as const;

export type ReceiptItem = {
  line_no: number;
  product: string;         // as printed: "QUESO GRANA PADANO"
  display: string;         // "Queso grana padano"
  quantity: number;
  weight_kg: number | null;
  unit_price: number | null; // € per unit, or €/kg when weight_kg is set
  amount: number;
  group: string;
  avoid: boolean;
};

export type Receipt = {
  id: number;
  transaction_id: string;
  store: string;
  purchased_at: string | null;
  invoice_no: string | null;
  total: number;
  matches_transaction: boolean;
  pdf_url: string | null;  // API path, e.g. /money/receipts/3/pdf (PDF tickets)
  image_urls: string[];    // screenshot tickets: /money/receipts/3/image/1 …
  items: ReceiptItem[];
};

export type StoreOffer = { store: string; product: string; display: string; date: string; basis: "kg" | "unit"; price: number };
export type GroceryStores = {
  start: string;
  total: number;
  stores: { store: string; receipts: number; spend: number; share: number; avg_ticket: number; avoid_share: number;
            last_date: string; top_groups: { group: string; amount: number }[] }[];
  matches: { generic: string; basis: "kg" | "unit"; offers: StoreOffer[]; cheapest: string; spread_pct: number }[];
  elsewhere: { store: string; other: string; items: number; paid: number; would_pay: number; diff: number }[];
  unlabelled: number;
};

export type BudgetPlanRow = {
  category: string;
  emoji: string;
  fixed: boolean;          // a bill (rent) — kept as is
  current: number;         // this month's budget
  typical: number;         // median month, last 12 complete months
  average: number;
  last: number;
  months_active: number;
  suggested: number;
  history: number[];       // last 12 complete months, oldest first
};

export type BudgetPlan = {
  effective_month: string;
  months: string[];
  goal: number;
  avg_income: number;
  current_total: number;
  suggested_total: number;
  rows: BudgetPlanRow[];
};

export type GroceryWindow = "ticket" | "week" | "month" | "3m" | "12m";

export type GrocerySummary = {
  start: string;
  receipts: number;
  total: number;
  groups: { group: string; amount: number; share: number }[];
  avoid_total: number;
  avoid_share: number;
  avoid_items: { product: string; display: string; group: string; times: number; amount: number; last_date: string }[];
  months: { month: string; total: number; avoid: number }[];
};

export type GroceryProduct = {
  product: string;
  display: string;
  group: string;
  avoid: boolean;
  per_kg: boolean;
  times: number;
  spent: number;
  last_date: string;
  first_price: number;
  last_price: number;
  change_pct: number;
  history: { date: string; price: number }[];
};

export type GroceryProductPatch = { product: string; group?: string; avoid?: boolean; reset?: boolean };

export type RecentGrocery = {
  product: string;
  display: string;
  group: string;
  avoid: boolean;
  times: number;
  last_date: string;
};

export type TransactionCreate = {
  date?: string;         // defaults to today
  name: string;
  amount: number;        // always positive from UI; API applies sign based on sign field
  sign?: "+" | "-";     // "-" = expense (default), "+" = reimbursement / income
  category: string;
  subcategory?: string;
  account?: string;
  notes?: string;
  vehicle_id?: number;   // a car / scooter cost; 0 on a patch clears it
  /** Transfer in one go: `account` = from (−), `to_account` = to (+) → two linked rows. */
  to_account?: string;
};

export type TransactionPatch = Partial<Omit<TransactionCreate, "date" | "to_account"> & { date: string }>;

export type MerchantSuggestion = {
  name: string;
  last_used: string;
  /** Category this merchant is most often filed under */
  category: string | null;
  subcategory?: string | null;
};

export type CategoryMeta = {
  key: string;
  emoji: string;
};

export type MoneyMeta = {
  categories: CategoryMeta[];
  accounts: string[];
  defaults: { account: string; category: string };
  savings_goal: number;  // monthly savings target
};

export type CategoryBudget = {
  category: string;
  spent: number;
  budget: number;
  remaining: number;
  velocity: number;
  status: string;
  is_fixed: boolean;
};

export type MonthHistory = {
  month: string;
  total_spent: number;
  total_income: number;
  savings: number;
  savings_rate: number;
  total_budget: number;
  on_budget: boolean;
};

export type SavingsStreak = {
  current_streak: number;
  best_streak: number;
  success_rate: number;
};

export type TrendsData = {
  months: MonthHistory[];
  savings_streak: SavingsStreak;
  avg_monthly_spent: number;
  avg_monthly_income: number;
  avg_savings_rate: number;
};

export type CategoryMonthSpend = {
  category: string;
  month: string;
  spent: number;
};

export type CategoryTrendsData = {
  items: CategoryMonthSpend[];
  months: string[];
  categories: string[];
};

export type MonthSummary = {
  month: string;
  total_spent: number;
  total_income: number;
  total_budget: number;
  days_elapsed: number;
  days_in_month: number;
  velocity: number;
  categories: CategoryBudget[];
};

export type BudgetAlert = {
  category: string;
  velocity: number;
  spent: number;
  budget: number;
  status: string;
};

export type MonthOverview = MonthSummary & {
  daily_burn_rate: number;
  projected_month_end: number;
  projected_savings: number;
  alerts: BudgetAlert[];
  // Adjusted (discretionary-only) metrics — fixed bills amortised over the month
  adjusted_velocity: number;
  fixed_spent: number;
  fixed_budget: number;
  discretionary_spent: number;
  discretionary_budget: number;
  projected_month_end_adjusted: number;
  projected_savings_adjusted: number;
  // Income the month will end with (salary from the roster estimate if not in yet)
  projected_income: number;
  expected_salary: number | null;
  salary_received: boolean;
  income_source: "roster" | "average" | "actual";
};

export type MonthDetail = {
  month: string;
  income: number;
  spent: number;
  savings: number;
  savings_rate: number;
  mom_income_pct: number | null;
  mom_expenses_pct: number | null;
  yoy_income_pct: number | null;
  yoy_expenses_pct: number | null;
};

export type HistoricalData = {
  months: MonthDetail[];
  avg_monthly_income: number;
  avg_monthly_spent: number;
  avg_savings_rate: number;
};

export type ForecastData = {
  predicted_spent: number;
  predicted_income: number;
  predicted_savings: number;
  based_on_months: string[];
};

export type AccountBalance = {
  name: string;
  balance: number;
  account_type: string;
};

// Account types a user may assign when creating an account. Mirrors ACCOUNT_TYPES
// in domains/money/money_config.py. "Unknown" is reserved for legacy accounts and
// is never offered in the UI.
export const ACCOUNT_TYPES = ["Checking", "Savings", "Investment", "Crypto Investment"] as const;
export type AccountType = (typeof ACCOUNT_TYPES)[number];
export const INVESTMENT_ACCOUNT_TYPES = new Set<string>(["Investment", "Crypto Investment"]);

export type AccountInfo = {
  name: string;
  account_type: string;
  is_active: boolean;
};

export type AccountCreate = {
  name: string;
  account_type: AccountType;
};

export type TransferHoldingsResult = {
  moved: number;
  merged: number;
  to_account: string;
};

export type PortfolioSummary = {
  accounts: AccountBalance[];
  total_net_worth: number;
  total_investments: number;
  total_liquid: number;
  investment_pct: number;
  liquid_pct: number;
};


export type DaySpend = {
  day_name: string;
  total: number;
};

export type WeekSpend = {
  week_num: number;
  total: number;
};

export type SpendingPatterns = {
  by_day: DaySpend[];
  by_week: WeekSpend[];
};

export type SubcategoryBreakdown = {
  subcategory: string;
  total: number;
  count: number;
  variance_flag: boolean;
};

export type CategoryStats = {
  category: string;
  total: number;
  avg_per_month: number;
  count: number;
  min_tx: number;
  max_tx: number;
  pct_of_total: number;
  subcategories: SubcategoryBreakdown[];
  variance_flag: boolean;
};

export type LargeTxAnomaly = {
  id: string;
  date: string;
  name: string;
  amount: number;
  category: string | null;
  account: string | null;
  ratio: number;
};

export type CategorySpikeAnomaly = {
  category: string;
  current_spent: number;
  avg_spent: number;
  ratio: number;
};

export type AnomalyReport = {
  month: string;
  large_transactions: LargeTxAnomaly[];
  category_spikes: CategorySpikeAnomaly[];
};

// ── Money intelligence (Track A-II) ───────────────────────────────────────────

export type WaterfallItem = {
  name: string;
  amount: number;
};

export type WaterfallData = {
  month: string;
  income: number;
  categories: WaterfallItem[];
  savings: number;
  savings_rate: number;
};

export type EfficiencyRow = {
  category: string;
  avg_actual: number;
  budget: number;
  aggressive_cap: number;
  recoverable_per_month: number;
  flag: "over_budget" | "recoverable" | "efficient";
};

export type EfficiencyData = {
  window_months: number;
  rows: EfficiencyRow[];
  total_recoverable: number;
};

export type MonthlyAnomaly = {
  month: string;
  metric: "expenses" | "income" | "savings";
  value: number;
  mean: number;
  std: number;
  z_score: number;
  severity: "high" | "medium";
};

export type MonthlySeriesPoint = {
  month: string;
  expenses: number;
  income: number;
  savings: number;
};

export type MonthlyAnomalyReport = {
  window_months: number;
  series: MonthlySeriesPoint[];
  anomalies: MonthlyAnomaly[];
};

export type SeasonalMonth = {
  month_num: number;
  label: string;
  avg_expenses: number;
  avg_income: number;
  avg_savings: number;
  n_years: number;
};

export type SeasonalData = {
  months: SeasonalMonth[];
  most_expensive: string | null;
  cheapest: string | null;
};

export type DailyTotal = {
  date: string;
  total_spend: number;
  by_category: Record<string, number>;
};

// ── Investment portfolio (Track A-I) ─────────────────────────────────────────

export type AssetClass =
  | "equity_etf" | "stock" | "crypto" | "bond_etf" | "cash" | "commodity"
  | "fund" | "real_estate" | "pension" | "private" | "other";

export type PricingMode = "market" | "manual";

export type HoldingCreate = {
  account: string;
  ticker: string;
  isin?: string | null;
  name: string;
  asset_class: AssetClass;
  currency?: string;
  quantity: number;
  cost_basis_eur?: number | null;
  first_bought_at?: string | null;
  notes?: string | null;
  pricing_mode?: PricingMode;
  current_value_eur?: number | null; // manual holdings: initial total value
};

export type HoldingPatch = Partial<{
  quantity: number;
  cost_basis_eur: number | null;
  name: string;
  ticker: string;
  isin: string | null;
  asset_class: AssetClass;
  account: string;
  first_bought_at: string | null;
  notes: string | null;
  is_active: boolean;
}>;

export type Holding = {
  id: string;
  account: string;
  ticker: string;
  isin: string | null;
  name: string;
  asset_class: AssetClass;
  currency: string;
  quantity: number;
  cost_basis_eur: number | null;
  first_bought_at: string | null;
  notes: string | null;
  is_active: boolean;
  pricing_mode: PricingMode;
  current_price_eur: number | null;
  market_value_eur: number | null;
  unrealized_pnl_eur: number | null;
  unrealized_pnl_pct: number | null;
  day_change_eur: number | null;
  day_change_pct: number | null;
  ytd_change_pct: number | null;
  price_as_of: string | null;
  allocation_pct: number | null;
};

export type AllocationSlice = {
  label: string;
  value_eur: number;
  pct: number;
};

export type Mover = {
  holding_id: string;
  ticker: string;
  name: string;
  day_change_eur: number;
  day_change_pct: number;
};

export type PortfolioOverview = {
  as_of: string;
  total_value_eur: number;
  total_cost_basis_eur: number;
  total_pnl_eur: number;
  total_pnl_pct: number;
  day_change_eur: number;
  day_change_pct: number;
  ytd_pnl_eur: number;
  ytd_pnl_pct: number;
  ytd_since: string | null;      // first snapshot of the year
  contributed_ytd_eur: number;   // money added since ytd_since
  invested_eur: number;          // money in (cost paid; unknown-cost holdings at value)
  allocation_by_class: AllocationSlice[];
  allocation_by_account: AllocationSlice[];
  allocation_by_currency: AllocationSlice[];
  top_movers_up: Mover[];
  top_movers_down: Mover[];
  top_holdings: Holding[];
  holdings_count: number;
  liquid_accounts: AccountBalance[];
  total_liquid_eur: number;
  total_net_worth_eur: number;
  realized_pnl_total_eur: number;
  realized_pnl_ytd_eur: number;
};

export type PortfolioHistoryPoint = {
  date: string;
  total_value_eur: number;
  invested_eur: number;
};

export type HoldingHistoryPoint = {
  date: string;
  quantity: number;
  price_eur: number;
  value_eur: number;
};

export type PortfolioRange = "1M" | "3M" | "YTD" | "1Y" | "ALL";

export type SellHoldingBody = {
  to_account: string;
  quantity?: number;    // omit = sell everything
  price_eur?: number;   // omit = latest cached close
  fee_eur?: number;     // broker/management fee, subtracted from proceeds
  date?: string;
  notes?: string;
};

export type SellResult = {
  holding: Holding;
  transaction_id: string;
  quantity_sold: number;
  price_eur: number;
  fee_eur: number;
  proceeds_eur: number;  // net of fee
  realized_pnl_eur: number | null;
};

export type RealizedTrade = {
  id: number;
  holding_id: string;
  ticker: string;
  name: string;
  account: string;
  date: string;
  quantity: number;
  price_eur: number;
  proceeds_eur: number;
  cost_basis_sold_eur: number | null;
  realized_pnl_eur: number | null;
};

export type BuyHoldingBody = {
  from_account: string;
  quantity: number;
  price_eur?: number;   // omit = fetch today's live price
  fee_eur?: number;     // broker/management fee, added to cost basis
  date?: string;
  notes?: string;
};

export type BuyResult = {
  holding: Holding;
  transaction_id: string;
  quantity_bought: number;
  price_eur: number;
  fee_eur: number;
  cost_eur: number;   // total debited, including fee
};

export type IsinCandidate = {
  ticker: string;
  name: string | null;
  exchange: string | null;
  exchange_code: string | null;
  currency: string | null;
  has_data: boolean | null;        // probed against yfinance; null = not probed
  last_close_date: string | null;
};

export type IsinLookupResult = {
  isin: string;
  candidates: IsinCandidate[];
};

// ── Recurring Investment Plans (DCA) ─────────────────────────────────────────

export type Cadence = "weekly" | "biweekly" | "monthly" | "quarterly" | "yearly";

export type InvestmentPlanCreate = {
  holding_id: string;
  source_account: string;
  amount_eur: number;
  cadence: Cadence;
  day_of_month?: number | null;
  day_of_week?: number | null;
  start_date: string;
  end_date?: string | null;
  notes?: string | null;
};

export type InvestmentPlanPatch = Partial<{
  amount_eur: number;
  cadence: Cadence;
  day_of_month: number | null;
  day_of_week: number | null;
  source_account: string;
  end_date: string | null;
  next_execution_date: string;
  is_active: boolean;
  notes: string | null;
}>;

export type InvestmentPlan = {
  id: number;
  holding_id: string;
  ticker: string;
  holding_name: string;
  holding_account: string;
  source_account: string;
  amount_eur: number;
  cadence: Cadence;
  day_of_month: number | null;
  day_of_week: number | null;
  start_date: string;
  end_date: string | null;
  next_execution_date: string;
  last_executed_at: string | null;
  is_active: boolean;
  notes: string | null;
  total_contributed_eur: number;
  total_quantity_added: number;
  executions_count: number;
  monthly_equivalent_eur: number;
};

export type PlanExecution = {
  id: number;
  plan_id: number;
  execution_date: string;
  amount_eur: number;
  price_eur: number;
  quantity_added: number;
  transaction_id: string | null;
  status: string;
  notes: string | null;
  created_at: string;
};

export type PlanRunResult = {
  executed: PlanExecution[];
  dry_run: boolean;
};

// ── API methods ───────────────────────────────────────────────────────────────

export const moneyApi = {
  addTransaction: (body: TransactionCreate) =>
    proxyPost<Transaction>("/api/money/transactions", body),

  transactions: (params: {
    start?: string;
    end?: string;
    category?: string;
    account?: string;
    limit?: number;
    offset?: number;
  } = {}) => {
    const q = new URLSearchParams();
    if (params.start)    q.set("start", params.start);
    if (params.end)      q.set("end", params.end);
    if (params.category) q.set("category", params.category);
    if (params.account)  q.set("account", params.account);
    if (params.limit)    q.set("limit", String(params.limit));
    if (params.offset)   q.set("offset", String(params.offset));
    const qs = q.toString();
    return get<Transaction[]>(`/money/transactions${qs ? `?${qs}` : ""}`);
  },

  patchTransaction: (id: string, body: TransactionPatch) =>
    proxyPatch<Transaction>(`/api/money/transactions/${id}`, body),

  deleteTransaction: (id: string) =>
    proxyDel(`/api/money/transactions/${id}`),

  receipt: (txnId: string) =>
    get<Receipt>(`/money/transactions/${encodeURIComponent(txnId)}/receipt`),

  /** One Mercadona PDF, or one or more screenshots of an emailed ticket (El Corte Inglés…). */
  attachReceipt: async (txnId: string, files: File | File[]): Promise<Receipt> => {
    const fd = new FormData();
    for (const f of Array.isArray(files) ? files : [files]) fd.append("file", f);
    const path = `/api/money/transactions/${encodeURIComponent(txnId)}/receipt`;
    const res = await fetch(`${PROXY_BASE}${path}`, { method: "POST", body: fd, cache: "no-store" });
    if (!res.ok) throw new Error(await errorMessage(res, "Couldn't read that ticket"));
    return res.json();
  },

  removeReceipt: (txnId: string) =>
    proxyDel(`/api/money/transactions/${encodeURIComponent(txnId)}/receipt`),

  groceryStores: (window: GroceryWindow) =>
    get<GroceryStores>(`/money/groceries/stores?window=${window}`),

  grocerySummary: (window: GroceryWindow) =>
    get<GrocerySummary>(`/money/groceries/summary?window=${window}`),

  groceryProducts: () =>
    get<GroceryProduct[]>("/money/groceries/products"),

  patchGroceryProduct: (body: GroceryProductPatch) =>
    proxyPatch<GroceryProduct>("/api/money/groceries/products", body),

  recentGroceries: (days = 10) =>
    get<RecentGrocery[]>(`/money/groceries/recent?days=${days}`),

  accountBalance: (name: string) =>
    get<{ name: string; balance: number | null; account_type: string | null }>(
      `/money/accounts/${encodeURIComponent(name)}/balance`,
    ),

  budgetPlan: () => get<BudgetPlan>("/money/budget/plan"),

  saveBudget: (effective_month: string, amounts: Record<string, number>) =>
    proxyPut<BudgetPlan>("/api/money/budget", { effective_month, amounts }),

  saveMoneySettings: (body: { savings_goal: number }) =>
    proxyPut<{ savings_goal: number }>("/api/money/settings", body),

  merchants: (q: string) =>
    get<MerchantSuggestion[]>(`/money/autocomplete/merchants?q=${encodeURIComponent(q)}`),

  meta: () =>
    get<MoneyMeta>("/money/meta"),

  monthSummary: (month?: string) =>
    get<MonthSummary>(`/money/summary/month${month ? `?month=${month}` : ""}`),

  trends: (months?: number) =>
    get<TrendsData>(`/money/trends${months ? `?months=${months}` : ""}`),

  categoryTrends: (months?: number) =>
    get<CategoryTrendsData>(`/money/trends/categories${months ? `?months=${months}` : ""}`),

  monthOverview: (month?: string) =>
    get<MonthOverview>(`/money/overview${month ? `?month=${month}` : ""}`),

  historicalTrends: (months?: number) =>
    get<HistoricalData>(`/money/trends/historical${months ? `?months=${months}` : ""}`),

  forecast: () =>
    get<ForecastData>("/money/trends/forecast"),

  portfolio: () =>
    get<PortfolioSummary>("/money/portfolio"),

  // Account management
  accounts: (activeOnly = false) =>
    get<AccountInfo[]>(`/money/accounts${activeOnly ? "?active_only=true" : ""}`),

  createAccount: (body: AccountCreate) =>
    proxyPost<AccountInfo>("/api/money/accounts", body),

  patchAccount: (name: string, body: { account_type?: AccountType; is_active?: boolean }) =>
    proxyPatch<AccountInfo>(`/api/money/accounts/${encodeURIComponent(name)}`, body),

  transferAccountHoldings: (fromAccount: string, toAccount: string) =>
    proxyPost<TransferHoldingsResult>(
      `/api/money/accounts/${encodeURIComponent(fromAccount)}/transfer-holdings`,
      { to_account: toAccount },
    ),

  portfolioOverview: () =>
    get<PortfolioOverview>("/money/portfolio/overview"),

  portfolioHoldings: (opts?: { account?: string; asset_class?: AssetClass; include_inactive?: boolean }) => {
    const p = new URLSearchParams();
    if (opts?.account) p.set("account", opts.account);
    if (opts?.asset_class) p.set("asset_class", opts.asset_class);
    if (opts?.include_inactive) p.set("include_inactive", "true");
    const qs = p.toString();
    return get<Holding[]>(`/money/portfolio/holdings${qs ? `?${qs}` : ""}`);
  },

  portfolioHistory: (range: PortfolioRange = "1Y") =>
    get<PortfolioHistoryPoint[]>(`/money/portfolio/history?range=${range}`),

  holdingHistory: (id: string, range: PortfolioRange = "1Y") =>
    get<HoldingHistoryPoint[]>(`/money/portfolio/holding/${encodeURIComponent(id)}/history?range=${range}`),

  createHolding: (body: HoldingCreate) =>
    proxyPost<Holding>("/api/money/portfolio/holdings", body),

  patchHolding: (id: string, body: HoldingPatch) =>
    proxyPatch<Holding>(`/api/money/portfolio/holdings/${encodeURIComponent(id)}`, body),

  deleteHolding: (id: string) =>
    proxyDel(`/api/money/portfolio/holdings/${encodeURIComponent(id)}`),

  sellHolding: (id: string, body: SellHoldingBody) =>
    proxyPost<SellResult>(`/api/money/portfolio/holdings/${encodeURIComponent(id)}/sell`, body),

  buyHolding: (id: string, body: BuyHoldingBody) =>
    proxyPost<BuyResult>(`/api/money/portfolio/holdings/${encodeURIComponent(id)}/buy`, body),

  setHoldingValue: (id: string, body: { value_eur: number; date?: string }) =>
    proxyPost<Holding>(`/api/money/portfolio/holdings/${encodeURIComponent(id)}/value`, body),

  realizedTrades: (limit = 100) =>
    get<RealizedTrade[]>(`/money/portfolio/realized?limit=${limit}`),

  isinLookup: (isin: string) =>
    get<IsinLookupResult>(`/money/portfolio/isin-lookup?isin=${encodeURIComponent(isin)}`),

  // Recurring plans
  listPlans: (include_inactive = false) =>
    get<InvestmentPlan[]>(`/money/portfolio/plans${include_inactive ? "?include_inactive=true" : ""}`),

  planExecutions: (planId: number, limit = 100) =>
    get<PlanExecution[]>(`/money/portfolio/plans/${planId}/executions?limit=${limit}`),

  createPlan: (body: InvestmentPlanCreate) =>
    proxyPost<InvestmentPlan>("/api/money/portfolio/plans", body),

  patchPlan: (id: number, body: InvestmentPlanPatch) =>
    proxyPatch<InvestmentPlan>(`/api/money/portfolio/plans/${id}`, body),

  deletePlan: (id: number) =>
    proxyDel(`/api/money/portfolio/plans/${id}`),

  runDuePlans: (dry_run = false) =>
    proxyPost<PlanRunResult>(`/api/money/portfolio/plans/run-due${dry_run ? "?dry_run=true" : ""}`, {}),


  spendingPatterns: (month?: string) =>
    get<SpendingPatterns>(`/money/spending/patterns${month ? `?month=${month}` : ""}`),

  categoryStats: () =>
    get<CategoryStats[]>("/money/categories/stats"),

  anomalies: (month?: string) =>
    get<AnomalyReport>(`/money/anomalies${month ? `?month=${month}` : ""}`),

  // Intelligence layer (Track A-II)
  waterfall: (month?: string) =>
    get<WaterfallData>(`/money/waterfall${month ? `?month=${month}` : ""}`),

  efficiency: (window = 12) =>
    get<EfficiencyData>(`/money/efficiency?window=${window}`),

  monthlyAnomalies: (window = 24) =>
    get<MonthlyAnomalyReport>(`/money/anomalies/monthly?window=${window}`),

  seasonal: () =>
    get<SeasonalData>("/money/seasonal"),

  dailyTotals: (start: string, end: string) =>
    get<DailyTotal[]>(`/money/daily-totals?start=${start}&end=${end}`),

  subcategories: (category: string, q?: string) => {
    const params = new URLSearchParams({ category });
    if (q) params.set("q", q);
    return get<string[]>(`/money/autocomplete/subcategories?${params.toString()}`);
  },
};

// ── Display helpers ───────────────────────────────────────────────────────────

export function fmtAmount(amount: number): string {
  return `€${Math.abs(amount).toFixed(2)}`;
}

/** Same-origin URL for a ticket PDF (the API path proxied under /api). */
export function receiptPdfHref(r: Receipt): string | null {
  return r.pdf_url ? `/api${r.pdf_url}` : null;
}

export function receiptImageHrefs(r: Receipt): string[] {
  return (r.image_urls ?? []).map((u) => `/api${u}`);
}

export function isExpense(t: Transaction): boolean {
  return t.amount < 0;
}

export function isIncome(t: Transaction): boolean {
  return t.amount >= 0;
}
