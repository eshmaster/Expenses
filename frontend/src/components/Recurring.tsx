import { Recurring as RecurringData, money } from "../lib";

export default function Recurring({ data }: { data: RecurringData | null }) {
  if (!data || data.subscriptions.length === 0) return null;

  return (
    <div className="rounded-card bg-card p-6 shadow-card">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-500">Recurring / subscriptions</h2>
        <span className="text-sm text-slate-500">
          ~<span className="font-semibold tabular-nums text-slate-700">{money(data.monthly_total_base, "MYR")}</span>/mo
        </span>
      </div>

      <ul className="mt-4 divide-y divide-slate-100">
        {data.subscriptions.map((s) => (
          <li key={s.merchant} className="flex items-center justify-between gap-3 py-3">
            <div className="min-w-0">
              <span className="text-sm font-medium text-slate-800">{s.merchant}</span>
              <p className="text-xs text-slate-400">
                {s.period} · {s.occurrences}× · next ≈ {new Date(s.next_estimated).toLocaleDateString()}
              </p>
            </div>
            <div className="shrink-0 text-right">
              <div className="text-sm font-semibold tabular-nums text-slate-700">
                {money(s.amount, s.currency)}
              </div>
              <div className="text-xs text-slate-400">~{money(s.monthly_estimate, "MYR")}/mo</div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
