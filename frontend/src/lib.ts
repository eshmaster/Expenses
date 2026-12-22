// Shared types, API access and formatting.

export type Auth = { connected: boolean; needs_reconnect?: boolean; email?: string };

export type GmailStatus = {
  ai_configured: boolean;
  ai_provider: string;
  for_ai: number;
  outdated: number;
  sync_left: number;
  sync_months: number;
  last_new_email: string | null;
};

export type Txn = {
  id: number;
  merchant: string | null;
  merchant_raw: string | null;
  amount: string;
  amount_base: string | null;
  currency: string;
  direction: "debit" | "credit";
  date: string | null;
  card_last4: string | null;
  category: string;
  source: "receipt" | "bank_alert" | "manual";
  confidence: number;
  from_ai: boolean;
  duplicate_of_id: number | null;
  needs_review: boolean;
};

export type Ranked = { total: string; count: number };

export type Summary = {
  month: string;
  current_month: string;
  first_month: string;
  base_currency: string;
  spend_base: string;
  income_base: string;
  prev_spend_base: string;
  prev_is_partial: boolean;
  by_category: (Ranked & { category: string })[];
  top_merchants: (Ranked & { merchant: string })[];
  monthly_trend: { month: string; total: string }[];
  unconverted_count: number;
};

export type Anomaly = {
  transaction_id: number;
  type: "large_amount" | "new_merchant" | "foreign_currency" | "repeat_charge";
  message: string;
};

export type Budget = {
  category: string;
  limit: string;
  spent: string;
  pct: number;
  status: "ok" | "near" | "over";
};

export type Subscription = {
  merchant: string;
  category: string;
  currency: string;
  amount: string;
  period: string;
  occurrences: number;
  next_estimated: string;
  monthly_estimate: string;
};

export type Recurring = { subscriptions: Subscription[]; monthly_total_base: string };

export type AuditEntry = { id: number; ts: string | null; action: string; status_code: number | null };

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Can't reach the app's server. Is Docker running?", 0);
  }
  if (r.ok) return r.status === 204 ? (undefined as T) : r.json();
  const detail = (await r.json().catch(() => null))?.detail;
  const message =
    typeof detail === "string"
      ? detail
      : Array.isArray(detail)
        ? detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join(", ")
        : `Something went wrong (error ${r.status}).`;
  throw new ApiError(message, r.status);
}

const WHOLE = new Set(["IDR", "JPY", "KRW", "VND"]); // no cents in daily use

export function money(amount: string | number, currency: string): string {
  const digits = WHOLE.has(currency) ? 0 : 2;
  const n = Math.abs(Number(amount)).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return `${currency} ${n}`;
}

export function signed(t: Pick<Txn, "direction" | "amount" | "currency">): string {
  return (t.direction === "credit" ? "+" : "−") + money(t.amount, t.currency);
}

const date = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", o);
const DAY = date({ weekday: "short", day: "numeric", month: "short", year: "numeric" });
const SHORT = date({ day: "numeric", month: "short", year: "numeric" });
const MONTH = date({ month: "long", year: "numeric" });
const MON = date({ month: "short" });

export const fmtDay = (d: string) => DAY.format(new Date(d));
export const fmtDate = (d: string | null) => (d ? SHORT.format(new Date(d)) : "No date");
export const fmtMonth = (key: string) => MONTH.format(new Date(`${key}-01T00:00`));
export const fmtMon = (key: string) => MON.format(new Date(`${key}-01T00:00`)).slice(0, 3) // en-GB says "Sept";

export function shiftMonth(key: string, by: number): string {
  const [y, m] = key.split("-").map(Number);
  const i = y * 12 + m - 1 + by;
  return `${Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`;
}

export const SOURCE: Record<Txn["source"], string> = {
  receipt: "Receipt",
  bank_alert: "Bank alert",
  manual: "Added by you",
};

export const ICON: Record<string, string> = {
  "Food & Dining": "🍜",
  Groceries: "🛒",
  Transport: "🚗",
  Shopping: "🛍️",
  Entertainment: "🎮",
  Software: "💻",
  "Bills & Utilities": "💡",
  Health: "💊",
  Education: "📚",
  Travel: "✈️",
  Transfers: "🔁",
  Income: "💰",
  Other: "🧾",
};
