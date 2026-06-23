// Shared types + small helpers for the Expenses frontend.

export type Health = {
  status: string;
  app: string;
  database: { ok: boolean; encrypted: boolean; cipher_version?: string; error?: string };
};

export type AuthStatus = { connected: boolean; email?: string; scopes?: string };

export type Txn = {
  id: number;
  merchant: string | null;
  amount: string;
  currency: string;
  direction: "debit" | "credit";
  date: string | null;
  card_last4: string | null;
  category: string | null;
  source: string;
  confidence: number;
  parser: string | null;
  duplicate_of_id: number | null;
  reviewed: boolean;
  needs_review: boolean;
};

export type LlmStatus = { configured: boolean; provider: string };

export type Anomaly = {
  transaction_id: number;
  type: "large_amount" | "new_merchant" | "foreign_currency" | "duplicate";
  message: string;
  merchant: string;
  amount: string;
  currency: string;
  date: string | null;
};

export type BudgetRow = {
  category: string;
  limit: string | null;
  spent: string;
  currency: string;
  pct: number | null;
  status: "none" | "ok" | "near" | "over";
};

export type Subscription = {
  merchant: string;
  currency: string;
  amount: string;
  period: string;
  occurrences: number;
  avg_interval_days: number;
  last_date: string;
  next_estimated: string;
  monthly_estimate: string;
};

export type Recurring = { subscriptions: Subscription[]; monthly_total_base: string };

export type AuditEntry = {
  id: number;
  ts: string | null;
  action: string;
  method: string | null;
  path: string | null;
  status_code: number | null;
  detail: string | null;
};

export type CcyTotal = { currency: string; total: string };

export type Summary = {
  month: string;
  base_currency: string;
  spend_by_currency: CcyTotal[];
  income_by_currency: CcyTotal[];
  by_category: { category: string; total: string }[];
  top_merchants: { merchant: string; total: string }[];
  monthly_trend: { month: string; total: string }[];
  other_currency_count: number;
};

export async function getJSON<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`GET ${url} -> HTTP ${r.status}`);
  return r.json();
}

export async function sendJSON<T>(
  url: string,
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  body?: unknown
): Promise<T | null> {
  const r = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    const detail = await r.text().catch(() => "");
    throw new Error(`${method} ${url} -> HTTP ${r.status} ${detail}`);
  }
  return r.status === 204 ? null : r.json();
}

// Group-and-2dp formatting, locale-stable (MYR 3,500.00 — not 3.500,00).
export function money(amount: string | number, currency?: string): string {
  const n = Number(amount).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${currency} ${n}` : n;
}

// Total for the base currency out of a per-currency list.
export function baseTotal(list: CcyTotal[], base: string): string {
  return list.find((c) => c.currency === base)?.total ?? "0";
}

// Muted, non-rainbow palette for the category chart (accent green first).
export const CHART_COLORS = [
  "#16a34a", "#0ea5e9", "#14b8a6", "#6366f1", "#f59e0b",
  "#64748b", "#84cc16", "#ec4899", "#0891b2", "#94a3b8",
  "#22c55e",
];
