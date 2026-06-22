import { useState } from "react";
import { Txn, money, sendJSON } from "../lib";

export default function ReviewQueue({
  items,
  categories,
  onMutated,
}: {
  items: Txn[];
  categories: string[];
  onMutated: () => void;
}) {
  const [busyId, setBusyId] = useState<number | null>(null);

  if (items.length === 0) return null;

  const act = async (id: number, fn: () => Promise<unknown>) => {
    setBusyId(id);
    try {
      await fn();
      onMutated();
    } finally {
      setBusyId(null);
    }
  };

  const confirm = (t: Txn) =>
    act(t.id, () => sendJSON(`/api/transactions/${t.id}`, "PATCH", { reviewed: true }));
  const keepBoth = (t: Txn) =>
    act(t.id, () =>
      sendJSON(`/api/transactions/${t.id}`, "PATCH", { is_duplicate: false, reviewed: true })
    );
  const remove = (t: Txn) =>
    act(t.id, () => sendJSON(`/api/transactions/${t.id}`, "DELETE"));
  const setCategory = (t: Txn, category: string) =>
    act(t.id, () => sendJSON(`/api/transactions/${t.id}`, "PATCH", { category }));

  return (
    <div className="rounded-card border border-amber-200 bg-amber-50/40 p-6 shadow-card">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-amber-800">Needs review</h2>
        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-700">
          {items.length}
        </span>
      </div>
      <p className="mt-1 text-xs text-amber-700/80">
        Low-confidence parses and suspected duplicates. Confirm, fix, or remove them.
      </p>

      <ul className="mt-4 space-y-3">
        {items.map((t) => {
          const isDup = t.duplicate_of_id !== null;
          return (
            <li key={t.id} className="rounded-xl bg-card p-3 shadow-sm">
              <div className="flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-slate-800">
                      {t.merchant || "(unknown merchant)"}
                    </span>
                    {isDup ? (
                      <Badge tone="violet">possible duplicate of #{t.duplicate_of_id}</Badge>
                    ) : (
                      <Badge tone="amber">low confidence {Math.round(t.confidence * 100)}%</Badge>
                    )}
                  </div>
                  <p className="text-xs text-slate-400">
                    {t.date ? new Date(t.date).toLocaleDateString() : "no date"} · {t.source}
                    {t.parser ? ` · ${t.parser}` : ""}
                  </p>
                </div>
                <span
                  className={
                    "shrink-0 text-sm font-semibold tabular-nums " +
                    (t.direction === "credit" ? "text-money-in" : "text-money-out")
                  }
                >
                  {t.direction === "credit" ? "+" : "−"}
                  {money(t.amount, t.currency)}
                </span>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <select
                  value={t.category ?? "Other"}
                  disabled={busyId === t.id}
                  onChange={(e) => setCategory(t, e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs text-slate-600"
                >
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>

                <div className="ml-auto flex gap-2">
                  {isDup ? (
                    <button
                      onClick={() => keepBoth(t)}
                      disabled={busyId === t.id}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                    >
                      Keep both
                    </button>
                  ) : (
                    <button
                      onClick={() => confirm(t)}
                      disabled={busyId === t.id}
                      className="rounded-lg bg-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
                    >
                      Confirm
                    </button>
                  )}
                  <button
                    onClick={() => remove(t)}
                    disabled={busyId === t.id}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-money-out hover:bg-red-50"
                  >
                    Delete
                  </button>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Badge({ tone, children }: { tone: "amber" | "violet"; children: React.ReactNode }) {
  const cls =
    tone === "violet"
      ? "bg-violet-50 text-violet-700"
      : "bg-amber-100 text-amber-700";
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${cls}`}>{children}</span>;
}
