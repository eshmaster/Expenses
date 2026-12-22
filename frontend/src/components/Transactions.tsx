import { useMemo, useState } from "react";
import type { AppData } from "../App";
import { Txn, fmtDay, fmtMonth, money, shiftMonth } from "../lib";
import { Amount, CategoryIcon, CategorySelect, Empty, PageTitle, Pill, describe } from "./ui";

const PAGE = 100;

export default function Transactions({ data, category, setCategory, onAdd, onEdit, onCategory }: {
  data: AppData; category: string; setCategory: (c: string) => void;
  onAdd: () => void; onEdit: (t: Txn) => void; onCategory: (t: Txn, c: string) => void;
}) {
  const { txns, summary: s, categories } = data;
  const [query, setQuery] = useState("");
  const [month, setMonth] = useState(category ? s.month : "");
  const [type, setType] = useState("");
  const [showLinked, setShowLinked] = useState(false);
  const [limit, setLimit] = useState(PAGE);

  const months = useMemo(() => {
    const out = [];
    for (let m = s.current_month; m >= s.first_month && out.length < 60; m = shiftMonth(m, -1)) out.push(m);
    return out;
  }, [s.current_month, s.first_month]);

  const q = query.trim().toLowerCase();
  const matching = txns.filter((t) =>
    (!q || `${t.merchant} ${t.merchant_raw} ${t.category} ${t.amount}`.toLowerCase().includes(q)) &&
    (!month || t.date?.startsWith(month)) && (!category || t.category === category) && (!type || t.direction === type));
  const linked = matching.filter((t) => t.duplicate_of_id).length;
  const shown = showLinked ? matching : matching.filter((t) => !t.duplicate_of_id);
  const spent = shown.reduce((sum, t) =>
    t.category === "Transfers" || t.duplicate_of_id || (t.direction === "credit" && t.category === "Income") ? sum
      : sum + Number(t.amount_base ?? 0) * (t.direction === "debit" ? 1 : -1), 0); // refunds lower spending

  const days = new Map<string, Txn[]>();
  for (const t of shown.slice(0, limit)) {
    const key = t.date?.slice(0, 10) ?? "";
    days.set(key, [...(days.get(key) ?? []), t]);
  }
  const filtered = q || month || category || type;
  const reset = () => { setQuery(""); setMonth(""); setCategory(""); setType(""); };

  return (
    <>
      <PageTitle actions={<>
        <a className="btn-quiet" href="/api/export/transactions.csv">Export CSV</a>
        <a className="btn-quiet" href={`/api/export/summary.pdf?month=${month || s.month}`}>PDF report</a>
        <button className="btn-primary" onClick={onAdd}>Add transaction</button>
      </>}>Transactions</PageTitle>

      <div className="card overflow-hidden">
        <div className="grid grid-cols-2 gap-2 border-b border-slate-200 p-3 sm:grid-cols-[1fr_auto_auto_auto] sm:p-4">
          <input type="search" aria-label="Search" placeholder="Search a shop or amount" className="field col-span-2 sm:col-span-1" value={query} onChange={(e) => setQuery(e.target.value)} />
          <select aria-label="Month" className="field" value={month} onChange={(e) => setMonth(e.target.value)}>
            <option value="">All months</option>{months.map((m) => <option key={m} value={m}>{fmtMonth(m)}</option>)}
          </select>
          <select aria-label="Category" className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>{categories.map((c) => <option key={c}>{c}</option>)}
          </select>
          <select aria-label="Type" className="field col-span-2 sm:col-span-1" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">In and out</option><option value="debit">Money out</option><option value="credit">Money in</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-50 px-4 py-2.5 text-sm text-slate-600">
          <span>{shown.length} {shown.length === 1 ? "transaction" : "transactions"} · <span className="font-medium tabular-nums text-slate-900">{money(Math.max(0, spent), s.base_currency)}</span> spent</span>
          {linked > 0 && (
            <label className="flex cursor-pointer items-center gap-2">
              <input type="checkbox" className="h-4 w-4 accent-accent" checked={showLinked} onChange={(e) => setShowLinked(e.target.checked)} />
              Show {linked} matched card {linked === 1 ? "alert" : "alerts"}
            </label>
          )}
        </div>

        {shown.length === 0 && (
          <Empty title={filtered ? "No matches" : "No transactions yet"}>
            {filtered ? <button className="link" onClick={reset}>Clear filters</button> : "Connect Gmail in Settings, or add one yourself."}
          </Empty>
        )}

        {[...days].map(([day, rows]) => (
          <section key={day}>
            <h2 className="border-t border-slate-100 px-4 pb-1 pt-4 text-xs font-semibold text-slate-600">{day ? fmtDay(day) : "No date"}</h2>
            <ul>
              {rows.map((t) => (
                <li key={t.id} className={`flex items-center gap-3 px-4 py-2.5 hover:bg-slate-50 ${t.duplicate_of_id ? "opacity-60" : ""}`}>
                  <CategoryIcon category={t.category} />
                  <button onClick={() => onEdit(t)} aria-label={`Edit ${t.merchant || "unknown merchant"}`} className="min-w-0 flex-1 rounded text-left">
                    <span className="flex items-center gap-2">
                      <span className="truncate text-[15px] font-medium">{t.merchant || "Unknown merchant"}</span>
                      {t.duplicate_of_id ? <Pill>Matched</Pill> : t.needs_review && <Pill tone="amber">Check</Pill>}
                    </span>
                    <span className="block truncate text-xs text-slate-500">{describe(t).split(" · ").slice(1).join(" · ")}{t.from_ai && " · read by AI"}</span>
                  </button>
                  <div className="hidden sm:block">
                    <CategorySelect label={`Category for ${t.merchant || "unknown merchant"}`} value={t.category} categories={categories} onChange={(c) => onCategory(t, c)} />
                  </div>
                  <div className="sm:w-36"><Amount txn={t} base={s.base_currency} /></div>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {shown.length > limit && (
          <div className="border-t border-slate-100 p-3 text-center">
            <button className="btn-quiet" onClick={() => setLimit(limit + PAGE)}>Show more</button>
          </div>
        )}
      </div>
    </>
  );
}
