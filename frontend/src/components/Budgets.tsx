import { useState } from "react";
import { BudgetRow, money, sendJSON } from "../lib";

export default function Budgets({
  rows,
  categories,
  onMutated,
}: {
  rows: BudgetRow[];
  categories: string[];
  onMutated: () => void;
}) {
  const [adding, setAdding] = useState(false);
  const [cat, setCat] = useState("");
  const [limit, setLimit] = useState("");

  const save = async (category: string, value: string | null) => {
    await sendJSON(`/api/budgets/${encodeURIComponent(category)}`, "PUT", {
      limit: value ? Number(value) : null,
    });
    onMutated();
  };

  const addBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cat || !limit) return;
    await save(cat, limit);
    setCat("");
    setLimit("");
    setAdding(false);
  };

  const withLimit = rows.filter((r) => r.limit !== null);

  return (
    <div className="rounded-card bg-card p-6 shadow-card">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-500">Budgets (this month)</h2>
        <button
          onClick={() => setAdding((s) => !s)}
          className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50"
        >
          {adding ? "Cancel" : "+ Set budget"}
        </button>
      </div>

      {adding && (
        <form onSubmit={addBudget} className="mt-3 flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-3">
          <select
            value={cat}
            onChange={(e) => setCat(e.target.value)}
            required
            className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">Category…</option>
            {categories.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            type="number"
            min="1"
            step="0.01"
            placeholder="Monthly limit (MYR)"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
            required
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm tabular-nums"
          />
          <button
            type="submit"
            className="rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-white hover:bg-accent-hover"
          >
            Save
          </button>
        </form>
      )}

      {withLimit.length === 0 ? (
        <p className="mt-4 text-sm text-slate-400">
          No budgets yet. Set a monthly limit per category to track it.
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {withLimit.map((r) => {
            const pct = Math.min(100, Math.round((r.pct ?? 0) * 100));
            const bar =
              r.status === "over" ? "bg-money-out" : r.status === "near" ? "bg-amber-400" : "bg-accent";
            return (
              <li key={r.category} className="text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-slate-700">{r.category}</span>
                  <span className="flex items-center gap-2">
                    <span className="tabular-nums text-slate-500">
                      {money(r.spent)} / {money(r.limit ?? "0")}
                    </span>
                    {r.status === "over" && (
                      <span className="rounded-full bg-red-50 px-2 py-0.5 text-[11px] font-medium text-money-out">
                        over
                      </span>
                    )}
                    {r.status === "near" && (
                      <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700">
                        near
                      </span>
                    )}
                    <button
                      onClick={() => save(r.category, null)}
                      title="Remove budget"
                      className="text-slate-300 hover:text-money-out"
                    >
                      ✕
                    </button>
                  </span>
                </div>
                <div className="mt-1 h-1.5 w-full rounded-full bg-slate-100">
                  <div className={`h-1.5 rounded-full ${bar}`} style={{ width: `${pct}%` }} />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
