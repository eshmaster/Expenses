import type { AppData } from "../App";
import { Anomaly, Txn } from "../lib";
import { Amount, CategoryIcon, Empty, PageTitle, Pill, describe } from "./ui";

const WHY: Record<Anomaly["type"], string> = {
  large_amount: "Larger than usual",
  repeat_charge: "Charged twice?",
  new_merchant: "New shop",
  foreign_currency: "Unusual currency",
};

export type ReviewItem = { txn: Txn; notes: Anomaly[] };

/** One entry per transaction, whatever the number of reasons to look at it. */
export function reviewItems(txns: Txn[], anomalies: Anomaly[]): ReviewItem[] {
  return txns
    .map((txn) => ({ txn, notes: anomalies.filter((a) => a.transaction_id === txn.id) }))
    .filter(({ txn, notes }) => txn.needs_review || notes.length);
}

function Row({ t, base }: { t: Txn; base: string }) {
  return (
    <div className="flex items-center gap-3">
      <CategoryIcon category={t.category} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-[15px] font-medium">{t.merchant || "Unknown merchant"}</p>
        <p className="truncate text-xs text-slate-500">{describe(t)} · {t.category}</p>
      </div>
      <Amount txn={t} base={base} />
    </div>
  );
}

export default function Review({ data, busy, onResolve, onEdit }: {
  data: AppData; busy: boolean;
  onResolve: (t: Txn, change: { reviewed: true; is_duplicate?: false }) => void; onEdit: (t: Txn) => void;
}) {
  const base = data.summary.base_currency;
  const items = reviewItems(data.txns, data.anomalies);
  return (
    <>
      <PageTitle>Review</PageTitle>
      {items.length === 0 ? (
        <div className="card"><Empty title="All clear">Anything uncertain or out of the ordinary will wait for you here.</Empty></div>
      ) : (
        <ul className="grid items-start gap-4 lg:grid-cols-2">
          {items.map(({ txn: t, notes }) => {
            const twin = data.txns.find((o) => o.id === t.duplicate_of_id);
            const name = t.merchant || "unknown merchant";
            return (
              <li key={t.id} className="card p-4 sm:p-5">
                <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
                  {twin ? <><Pill tone="amber">Same purchase?</Pill><span className="text-slate-600">Same amount, close in time. Only one is counted.</span></>
                    : t.needs_review && <><Pill tone="amber">Not sure</Pill><span className="text-slate-600">{t.from_ai ? "Read by AI" : "Unfamiliar email format"}. Is this right?</span></>}
                  {notes.map((n) => <span key={n.type} className="flex items-center gap-2"><Pill tone="amber">{WHY[n.type]}</Pill><span className="text-slate-600">{n.message}</span></span>)}
                </div>
                <div className="space-y-3"><Row t={t} base={base} />{twin && <Row t={twin} base={base} />}</div>
                <div className="mt-4 flex flex-wrap gap-2">
                  {twin ? (
                    <>
                      <button className="btn-primary" disabled={busy} aria-label={`${name}: same purchase`} onClick={() => onResolve(t, { reviewed: true })}>Yes, same purchase</button>
                      <button className="btn-quiet" disabled={busy} aria-label={`${name}: two purchases`} onClick={() => onResolve(t, { reviewed: true, is_duplicate: false })}>No, count both</button>
                    </>
                  ) : (
                    <>
                      <button className="btn-primary" disabled={busy} aria-label={`${name}: looks right`} onClick={() => onResolve(t, { reviewed: true })}>Looks right</button>
                      <button className="btn-quiet" disabled={busy} aria-label={`Edit ${name}`} onClick={() => onEdit(t)}>Fix or delete</button>
                    </>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
