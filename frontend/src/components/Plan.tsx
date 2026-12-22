import { FormEvent, useState } from "react";
import type { AppData } from "../App";
import { Budget, fmtDate, fmtMonth, money } from "../lib";
import { Bar, Card, CategoryIcon, Empty, Modal, PageTitle } from "./ui";

export default function Plan({ data, onSetBudget }: {
  data: AppData; onSetBudget: (category: string, limit: number | null) => Promise<boolean>;
}) {
  const { budgets, recurring, categories, summary: s } = data;
  const base = s.base_currency;
  const [editing, setEditing] = useState<Budget | "new" | null>(null);
  const [category, setCategory] = useState("");
  const [limit, setLimit] = useState("");
  const free = categories.filter((c) => !["Income", "Transfers"].includes(c) && !budgets.some((b) => b.category === c));
  const spentOn = (c: string) => s.by_category.find((x) => x.category === c)?.total ?? "0";

  const open = (b: Budget | "new") => {
    setCategory(b === "new" ? free[0] : b.category);
    setLimit(b === "new" ? "" : b.limit);
    setEditing(b);
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (await onSetBudget(category, Number(limit))) setEditing(null);
  };

  return (
    <>
      <PageTitle>Plan</PageTitle>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Card title={`Budgets for ${fmtMonth(s.month)}`} action={free.length > 0 && <button className="link" onClick={() => open("new")}>Add budget</button>}>
          {budgets.length === 0 ? <Empty title="No budgets yet">Pick a category and a monthly limit. You'll see when you're getting close.</Empty> : (
            <ul className="space-y-5">
              {budgets.map((b) => (
                <li key={b.category}>
                  <div className="mb-2 flex items-center gap-3">
                    <CategoryIcon category={b.category} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[15px] font-medium">{b.category}</p>
                      <p className="text-xs tabular-nums text-slate-600">{money(b.spent, base)} of {money(b.limit, base)}</p>
                    </div>
                    <span className={`text-sm font-medium tabular-nums ${b.status === "over" ? "text-danger" : ""}`}>
                      {money(Number(b.limit) - Number(b.spent), base)} {b.status === "over" ? "over" : "left"}
                    </span>
                    <button className="link" aria-label={`Edit ${b.category} budget`} onClick={() => open(b)}>Edit</button>
                  </div>
                  <Bar value={b.pct} label={`${b.category} budget`} tone={b.status === "over" ? "red" : b.status === "near" ? "amber" : "accent"} />
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Regular payments" action={recurring.subscriptions.length > 0 && (
          <span className="text-sm text-slate-600">about <span className="font-semibold tabular-nums text-slate-900">{money(recurring.monthly_total_base, base)}</span> a month</span>
        )}>
          {recurring.subscriptions.length === 0 ? <Empty title="None spotted yet">Anything charged at a steady interval appears here, including subscriptions you forgot.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {recurring.subscriptions.map((r) => (
                <li key={r.merchant} className="flex items-center gap-3 py-3 first:pt-0 last:pb-0">
                  <CategoryIcon category={r.category} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[15px] font-medium">{r.merchant}</p>
                    <p className="text-xs text-slate-600">{r.period[0].toUpperCase() + r.period.slice(1)} · next around {fmtDate(r.next_estimated)}</p>
                  </div>
                  <span className="text-[15px] font-semibold tabular-nums">{money(r.amount, r.currency)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {editing && (
        <Modal title={editing === "new" ? "Add budget" : `${editing.category} budget`} onClose={() => setEditing(null)}>
          <form onSubmit={save} className="space-y-4">
            {editing === "new" && (
              <label className="block"><span className="mb-1 block text-sm font-medium text-slate-700">Category</span>
                <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>{free.map((c) => <option key={c}>{c}</option>)}</select>
              </label>
            )}
            <label className="block"><span className="mb-1 block text-sm font-medium text-slate-700">Monthly limit ({base})</span>
              <input className="field tabular-nums" type="number" inputMode="decimal" min="1" step="0.01" required autoFocus value={limit} onChange={(e) => setLimit(e.target.value)} />
              <span className="mt-1 block text-xs text-slate-600">You've spent {money(spentOn(category), base)} on this in {fmtMonth(s.month)}.</span>
            </label>
            <div className="flex justify-between">
              {editing === "new" ? <span /> : (
                <button type="button" className="btn text-danger hover:bg-danger-soft" onClick={async () => (await onSetBudget(category, null)) && setEditing(null)}>Remove</button>
              )}
              <button className="btn-primary">Save</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
