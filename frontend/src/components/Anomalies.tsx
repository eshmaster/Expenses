import { Anomaly, money, sendJSON } from "../lib";

const LABEL: Record<Anomaly["type"], string> = {
  large_amount: "Unusually large",
  new_merchant: "New merchant",
  foreign_currency: "Foreign currency",
  duplicate: "Possible duplicate",
};

const TONE: Record<Anomaly["type"], string> = {
  large_amount: "bg-red-50 text-money-out",
  new_merchant: "bg-sky-50 text-sky-700",
  foreign_currency: "bg-violet-50 text-violet-700",
  duplicate: "bg-amber-50 text-amber-700",
};

export default function Anomalies({
  items,
  onMutated,
}: {
  items: Anomaly[];
  onMutated: () => void;
}) {
  if (items.length === 0) return null;

  const dismiss = async (id: number) => {
    await sendJSON(`/api/transactions/${id}`, "PATCH", { reviewed: true });
    onMutated();
  };

  return (
    <div className="rounded-card border border-red-100 bg-white p-6 shadow-card">
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold text-slate-700">Does this look right?</h2>
        <span className="rounded-full bg-red-50 px-2 py-0.5 text-xs font-medium text-money-out">
          {items.length}
        </span>
      </div>
      <p className="mt-1 text-xs text-slate-400">
        Unusual spending we spotted. Dismiss the ones you recognise.
      </p>

      <ul className="mt-4 space-y-2">
        {items.map((a) => (
          <li
            key={`${a.transaction_id}-${a.type}`}
            className="flex items-center justify-between gap-3 rounded-xl bg-slate-50 px-3 py-2.5"
          >
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${TONE[a.type]}`}>
                  {LABEL[a.type]}
                </span>
                <span className="truncate text-sm text-slate-700">{a.message}</span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">
                {a.merchant} · {a.date ? new Date(a.date).toLocaleDateString() : "no date"}
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-3">
              <span className="text-sm font-semibold tabular-nums text-money-out">
                {money(a.amount, a.currency)}
              </span>
              <button
                onClick={() => dismiss(a.transaction_id)}
                className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-white"
              >
                Dismiss
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
