import { useState } from "react";
import { Txn, money, sendJSON } from "../lib";

export default function TransactionsPanel({
  txns,
  categories,
  onMutated,
}: {
  txns: Txn[];
  categories: string[];
  onMutated: () => void;
}) {
  const [showForm, setShowForm] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const setCategory = async (t: Txn, category: string) => {
    setBusyId(t.id);
    setError(null);
    try {
      await sendJSON(`/api/transactions/${t.id}`, "PATCH", { category });
      onMutated();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (t: Txn) => {
    setBusyId(t.id);
    try {
      await sendJSON(`/api/transactions/${t.id}`, "DELETE");
      onMutated();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="rounded-card bg-card shadow-card p-6">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-500">
          Transactions <span className="text-slate-400">({txns.length})</span>
        </h2>
        <div className="flex items-center gap-2">
          <a
            href="/api/export/transactions.csv"
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
          >
            CSV
          </a>
          <a
            href="/api/export/summary.pdf"
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
          >
            PDF
          </a>
          <button
            onClick={() => setShowForm((s) => !s)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
          >
            {showForm ? "Cancel" : "+ Add transaction"}
          </button>
        </div>
      </div>

      {error && <p className="mt-3 text-sm text-money-out">{error}</p>}

      {showForm && (
        <ManualEntryForm
          categories={categories}
          onDone={() => {
            setShowForm(false);
            onMutated();
          }}
        />
      )}

      {txns.length === 0 ? (
        <p className="mt-4 text-sm text-slate-400">
          No transactions yet. Sync Gmail or add one manually.
        </p>
      ) : (
        <ul className="mt-4 divide-y divide-slate-100">
          {txns.map((t) => (
            <li key={t.id} className="flex items-center justify-between gap-3 py-3">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate text-sm font-medium text-slate-800">
                    {t.merchant || "(unknown merchant)"}
                  </span>
                  {t.duplicate_of_id !== null && (
                    <span className="rounded-full bg-violet-50 px-2 py-0.5 text-[11px] font-medium text-violet-700">
                      duplicate
                    </span>
                  )}
                  {t.needs_review && t.duplicate_of_id === null && (
                    <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700">
                      review
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-400">
                  {t.date ? new Date(t.date).toLocaleDateString() : "no date"}
                  {t.card_last4 ? ` · card ••${t.card_last4}` : ""} · {t.source}
                </p>
              </div>

              <select
                value={t.category ?? "Other"}
                disabled={busyId === t.id}
                onChange={(e) => setCategory(t, e.target.value)}
                className="shrink-0 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs text-slate-600 focus:border-accent focus:outline-none"
              >
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>

              <div className="w-28 shrink-0 text-right">
                <span
                  className={
                    "text-sm font-semibold tabular-nums " +
                    (t.direction === "credit" ? "text-money-in" : "text-money-out")
                  }
                >
                  {t.direction === "credit" ? "+" : "−"}
                  {money(t.amount, t.currency)}
                </span>
                {t.currency !== "MYR" && t.amount_base && (
                  <div className="text-[11px] tabular-nums text-slate-400">
                    ≈ {money(t.amount_base, "MYR")}
                  </div>
                )}
              </div>

              <button
                onClick={() => remove(t)}
                disabled={busyId === t.id}
                title="Delete"
                className="shrink-0 rounded-md px-2 py-1 text-slate-300 hover:bg-red-50 hover:text-money-out"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ManualEntryForm({
  categories,
  onDone,
}: {
  categories: string[];
  onDone: () => void;
}) {
  const [merchant, setMerchant] = useState("");
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState("MYR");
  const [direction, setDirection] = useState<"debit" | "credit">("debit");
  const [date, setDate] = useState("");
  const [category, setCategory] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await sendJSON("/api/transactions", "POST", {
        merchant,
        amount,
        currency,
        direction,
        date: date ? new Date(date).toISOString() : null,
        category: category || null,
      });
      onDone();
    } catch (err) {
      setError(String(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form onSubmit={submit} className="mt-4 grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-4 sm:grid-cols-3">
      <input
        required
        placeholder="Merchant"
        value={merchant}
        onChange={(e) => setMerchant(e.target.value)}
        className="col-span-2 rounded-lg border border-slate-200 px-3 py-2 text-sm sm:col-span-1"
      />
      <input
        required
        type="number"
        step="0.01"
        min="0.01"
        placeholder="Amount"
        value={amount}
        onChange={(e) => setAmount(e.target.value)}
        className="rounded-lg border border-slate-200 px-3 py-2 text-sm tabular-nums"
      />
      <input
        placeholder="MYR"
        value={currency}
        onChange={(e) => setCurrency(e.target.value.toUpperCase())}
        maxLength={3}
        className="rounded-lg border border-slate-200 px-3 py-2 text-sm uppercase"
      />
      <select
        value={direction}
        onChange={(e) => setDirection(e.target.value as "debit" | "credit")}
        className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
      >
        <option value="debit">Outgoing</option>
        <option value="credit">Incoming</option>
      </select>
      <input
        type="date"
        value={date}
        onChange={(e) => setDate(e.target.value)}
        className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600"
      />
      <select
        value={category}
        onChange={(e) => setCategory(e.target.value)}
        className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-600"
      >
        <option value="">Auto-categorize</option>
        {categories.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>

      {error && <p className="col-span-full text-sm text-money-out">{error}</p>}
      <div className="col-span-full flex justify-end">
        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
        >
          {submitting ? "Saving…" : "Save transaction"}
        </button>
      </div>
    </form>
  );
}
