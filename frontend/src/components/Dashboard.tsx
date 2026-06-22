import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { CHART_COLORS, Summary, baseTotal, money } from "../lib";

const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthLabel(key: string): string {
  const m = Number(key.split("-")[1]);
  return MONTH_LABELS[m - 1] ?? key;
}

export default function Dashboard({ summary }: { summary: Summary | null }) {
  if (!summary) {
    return (
      <div className="rounded-card bg-card shadow-card p-6 text-sm text-slate-400">
        Loading dashboard…
      </div>
    );
  }

  const base = summary.base_currency;
  const spend = baseTotal(summary.spend_by_currency, base);
  const income = baseTotal(summary.income_by_currency, base);
  const otherSpend = summary.spend_by_currency.filter((c) => c.currency !== base);

  const categoryData = summary.by_category.map((c) => ({
    name: c.category,
    value: Number(c.total),
  }));
  const trendData = summary.monthly_trend.map((m) => ({
    name: monthLabel(m.month),
    total: Number(m.total),
  }));
  const maxMerchant = Math.max(1, ...summary.top_merchants.map((m) => Number(m.total)));

  return (
    <div className="space-y-6">
      {/* KPI cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Kpi label={`Spent this month`} value={money(spend, base)} tone="out" />
        <Kpi label="Income this month" value={money(income, base)} tone="in" />
        <Kpi
          label="Net this month"
          value={money(String(Number(income) - Number(spend)), base)}
          tone="neutral"
        />
      </div>

      {otherSpend.length > 0 && (
        <p className="text-xs text-slate-400">
          Also spent {otherSpend.map((c) => money(c.total, c.currency)).join(", ")} in other
          currencies — excluded from the breakdowns below until multi-currency conversion (Phase 6).
        </p>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Spend by category */}
        <div className="rounded-card bg-card shadow-card p-6">
          <h3 className="text-sm font-medium text-slate-500">Spend by category ({base})</h3>
          {categoryData.length === 0 ? (
            <Empty />
          ) : (
            <div className="mt-2 flex items-center gap-4">
              <ResponsiveContainer width="55%" height={200}>
                <PieChart>
                  <Pie
                    data={categoryData}
                    dataKey="value"
                    nameKey="name"
                    innerRadius={50}
                    outerRadius={80}
                    paddingAngle={2}
                  >
                    {categoryData.map((_, i) => (
                      <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(v: number) => money(v, base)} />
                </PieChart>
              </ResponsiveContainer>
              <ul className="flex-1 space-y-1.5 text-sm">
                {categoryData.map((c, i) => (
                  <li key={c.name} className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2 text-slate-600">
                      <span
                        className="inline-block h-2.5 w-2.5 rounded-sm"
                        style={{ background: CHART_COLORS[i % CHART_COLORS.length] }}
                      />
                      {c.name}
                    </span>
                    <span className="tabular-nums text-slate-500">{money(c.value)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Monthly trend */}
        <div className="rounded-card bg-card shadow-card p-6">
          <h3 className="text-sm font-medium text-slate-500">Spending trend ({base})</h3>
          <ResponsiveContainer width="100%" height={216}>
            <BarChart data={trendData} margin={{ top: 16, right: 8, left: 8, bottom: 0 }}>
              <XAxis dataKey="name" tickLine={false} axisLine={false} fontSize={12} stroke="#94a3b8" />
              <YAxis tickLine={false} axisLine={false} fontSize={12} stroke="#94a3b8" width={48} />
              <Tooltip cursor={{ fill: "#f1f5f9" }} formatter={(v: number) => money(v, base)} />
              <Bar dataKey="total" fill="#16a34a" radius={[6, 6, 0, 0]} maxBarSize={40} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Top merchants */}
      <div className="rounded-card bg-card shadow-card p-6">
        <h3 className="text-sm font-medium text-slate-500">Top merchants ({base})</h3>
        {summary.top_merchants.length === 0 ? (
          <Empty />
        ) : (
          <ul className="mt-3 space-y-2.5">
            {summary.top_merchants.map((m) => (
              <li key={m.merchant} className="text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-slate-700">{m.merchant}</span>
                  <span className="tabular-nums text-slate-500">{money(m.total)}</span>
                </div>
                <div className="mt-1 h-1.5 w-full rounded-full bg-slate-100">
                  <div
                    className="h-1.5 rounded-full bg-accent"
                    style={{ width: `${(Number(m.total) / maxMerchant) * 100}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function Kpi({ label, value, tone }: { label: string; value: string; tone: "in" | "out" | "neutral" }) {
  const color = tone === "in" ? "text-money-in" : tone === "out" ? "text-money-out" : "text-slate-800";
  return (
    <div className="rounded-card bg-card shadow-card p-5">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${color}`}>{value}</p>
    </div>
  );
}

function Empty() {
  return <p className="mt-4 text-sm text-slate-400">No spending recorded this month yet.</p>;
}
