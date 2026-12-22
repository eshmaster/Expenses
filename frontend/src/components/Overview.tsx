import { Bar as ChartBar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { AppData } from "../App";
import { ICON, fmtMon, fmtMonth, money, shiftMonth } from "../lib";
import { Amount, Bar, Card, CategoryIcon, describe, Empty, PageTitle, Pill } from "./ui";
import MonthPicker from "./MonthPicker";

export default function Overview({ data, setMonth, go }: {
  data: AppData; setMonth: (m: string) => void; go: (view: string, category?: string) => void;
}) {
  const { summary: s, budgets, recurring, txns } = data;
  const base = s.base_currency;
  const spend = Number(s.spend_base);
  const income = Number(s.income_base);
  const prev = Number(s.prev_spend_base);
  const prevName = fmtMon(shiftMonth(s.month, -1));
  const diff = spend - prev;
  const recent = txns.filter((t) => t.date?.startsWith(s.month) && !t.duplicate_of_id).slice(0, 6);
  const topCategory = Number(s.by_category[0]?.total ?? 1);

  return (
    <>
      <PageTitle actions={<MonthPicker summary={s} setMonth={setMonth} />}>Overview</PageTitle>

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="flex flex-col lg:col-span-2">
          <p className="text-sm text-slate-600">Spent in {fmtMonth(s.month)}</p>
          <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">{money(spend, base)}</p>
          <p className="mt-2 text-sm text-slate-600">
            {prev > 0 ? (
              <>
                <span className="font-medium text-slate-900">{money(diff, base)} {diff >= 0 ? "more" : "less"}</span>{" "}
                than {s.prev_is_partial ? `by this day in ${prevName}` : `in ${prevName}`}
              </>
            ) : `Nothing to compare with in ${prevName}`}
          </p>
          <dl className="mt-auto grid grid-cols-2 gap-4 border-t border-slate-100 pt-4 text-sm max-lg:mt-5">
            <div>
              <dt className="text-slate-600">Money in</dt>
              <dd className={`mt-0.5 text-lg font-semibold tabular-nums ${income ? "text-accent" : ""}`}>
                {income ? "+" : ""}{money(income, base)}
              </dd>
            </div>
            <div>
              <dt className="text-slate-600">{!income || income >= spend ? "Left over" : "Overspent by"}</dt>
              <dd className={`mt-0.5 text-lg font-semibold tabular-nums ${income && income < spend ? "text-danger" : ""}`}>
                {income ? money(income - spend, base) : "—"}
              </dd>
            </div>
          </dl>
        </Card>

        <Card title={s.monthly_trend.at(-1)?.month === s.current_month ? "Last 6 months" : "6 months"} className="lg:col-span-3">
          <div role="img" aria-label={s.monthly_trend.map((m) => `${fmtMonth(m.month)}: ${money(m.total, base)}`).join(", ")}>
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={s.monthly_trend.map((m) => ({ ...m, total: Number(m.total) }))} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}
                onClick={(e) => e?.activePayload && setMonth(e.activePayload[0].payload.month)}>
                <CartesianGrid vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="month" tickFormatter={fmtMon} tickLine={false} axisLine={false} fontSize={12} stroke="#475569" />
                <YAxis tickCount={4} tickLine={false} axisLine={false} fontSize={12} stroke="#475569" width={44}
                  tickFormatter={(v: number) => (v >= 10000 ? `${Math.round(v / 1000)}k` : v.toLocaleString("en-US", { maximumFractionDigits: 0 }))} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} labelFormatter={(m: string) => fmtMonth(m)}
                  formatter={(v: number) => [money(v, base), "Spent"]}
                  contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 13 }} />
                <ChartBar dataKey="total" radius={[6, 6, 0, 0]} maxBarSize={44} className="cursor-pointer">
                  {s.monthly_trend.map((m) => <Cell key={m.month} fill={m.month === s.month ? "#15803d" : "#cbd5e1"} />)}
                </ChartBar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-5">
        <Card title="Where it went" className="lg:col-span-2">
          {s.by_category.length === 0 ? <Empty title="No spending this month" /> : (
            <ul className="-mx-2 space-y-1">
              {s.by_category.map((c) => (
                <li key={c.category}>
                  <button onClick={() => go("transactions", c.category)} className="w-full rounded-xl px-2 py-2 text-left hover:bg-slate-50">
                    <span className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate font-medium"><span aria-hidden className="mr-2">{ICON[c.category]}</span>{c.category}</span>
                      <span className="shrink-0 tabular-nums">
                        <span className="mr-2 text-xs text-slate-500">{Math.round((Number(c.total) / spend) * 100)}%</span>
                        {money(c.total, base)}
                      </span>
                    </span>
                    <Bar value={Number(c.total) / topCategory} label={c.category} />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {s.unconverted_count > 0 && (
            <p className="mt-3 text-xs text-amber-900">
              {s.unconverted_count} foreign {s.unconverted_count === 1 ? "charge isn't" : "charges aren't"} included: no exchange rate yet.
            </p>
          )}
        </Card>

        <div className="space-y-4 lg:col-span-3">
          <Card title="Recent" action={<button className="link" onClick={() => go("transactions")}>See all</button>}>
            {recent.length === 0 ? <Empty title="Nothing here yet" /> : (
              <ul className="divide-y divide-slate-100">
                {recent.map((t) => (
                  <li key={t.id} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                    <CategoryIcon category={t.category} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[15px] font-medium">{t.merchant || "Unknown merchant"}</p>
                      <p className="truncate text-xs text-slate-500">{describe(t)}</p>
                    </div>
                    <Amount txn={t} base={base} />
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="grid gap-4 sm:grid-cols-2">
            <Card title="Budgets" action={<button className="link" onClick={() => go("plan")}>Manage</button>}>
              {budgets.length === 0 ? <p className="text-sm text-slate-600">Set a monthly limit to see how you're tracking.</p> : (
                <ul className="space-y-3 text-sm">
                  {budgets.slice(0, 3).map((b) => (
                    <li key={b.category}>
                      <div className="mb-1.5 flex justify-between gap-2">
                        <span className="truncate font-medium">{b.category}</span>
                        <span className={`shrink-0 tabular-nums ${b.status === "over" ? "font-medium text-danger" : "text-slate-600"}`}>
                          {money(Number(b.limit) - Number(b.spent), base)} {b.status === "over" ? "over" : "left"}
                        </span>
                      </div>
                      <Bar value={b.pct} label={`${b.category} budget`} tone={b.status === "over" ? "red" : b.status === "near" ? "amber" : "accent"} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="Coming up" action={<button className="link" onClick={() => go("plan")}>All</button>}>
              {recurring.subscriptions.length === 0 ? (
                <p className="text-sm text-slate-600">Regular payments show up here after a second charge.</p>
              ) : (
                <ul className="space-y-2.5 text-sm">
                  {[...recurring.subscriptions].sort((a, b) => a.next_estimated.localeCompare(b.next_estimated)).slice(0, 4).map((r) => (
                    <li key={r.merchant} className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium">{r.merchant}</span>
                      <span className="flex shrink-0 items-center gap-2 tabular-nums text-slate-600">
                        {money(r.amount, r.currency)}<Pill>{new Date(`${r.next_estimated}T00:00`).getDate()} {fmtMon(r.next_estimated.slice(0, 7))}</Pill>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      </div>
    </>
  );
}
