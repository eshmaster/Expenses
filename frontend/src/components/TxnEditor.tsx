import { FormEvent, useState } from "react";
import { Txn, api } from "../lib";
import { Modal } from "./ui";

const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60_000).toISOString().slice(0, 10);

/** Add a transaction, or fix an existing one (`txn`). */
export default function TxnEditor({ txn, categories, base, onClose, onSaved }: {
  txn?: Txn; categories: string[]; base: string; onClose: () => void; onSaved: (message: string) => void;
}) {
  const [f, setF] = useState({
    merchant: txn?.merchant ?? "",
    amount: txn?.amount ?? "",
    currency: txn?.currency ?? base,
    direction: txn?.direction ?? "debit",
    date: txn?.date?.slice(0, 10) ?? today(),
    category: txn?.category ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");
  const set = (key: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [key]: e.target.value });

  const run = async (work: () => Promise<unknown>, message: string) => {
    setBusy(true);
    setError("");
    try {
      await work();
      onSaved(message);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const save = (e: FormEvent) => {
    e.preventDefault();
    const body = { ...f, category: f.category || null, date: `${f.date}T12:00:00` } as Record<string, unknown>;
    // Send only what changed, so an untouched field isn't recorded as a correction.
    if (txn) {
      if (f.date === txn.date?.slice(0, 10)) delete body.date;
      for (const k of ["merchant", "amount", "currency", "direction", "category"] as const) if (f[k] === (txn[k] ?? "")) delete body[k];
      return run(() => api(`/api/transactions/${txn.id}`, "PATCH", { ...body, reviewed: true }), "Saved");
    }
    return run(() => api("/api/transactions", "POST", body), "Added");
  };

  const label = "mb-1 block text-sm font-medium text-slate-700";
  return (
    <Modal title={txn ? "Edit transaction" : "Add transaction"} onClose={onClose}>
      <form onSubmit={save} className="grid grid-cols-2 gap-4">
        <label className="col-span-2"><span className={label}>Where</span>
          <input className="field" required maxLength={256} autoFocus value={f.merchant} onChange={set("merchant")} /></label>
        <label><span className={label}>Amount</span>
          <input className="field tabular-nums" required type="number" inputMode="decimal" step="0.01" min="0.01" value={f.amount} onChange={set("amount")} /></label>
        <label><span className={label}>Currency</span>
          <input className="field uppercase" required pattern="[A-Za-z]{3}" title="3-letter code, e.g. MYR" maxLength={3} value={f.currency}
            onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase() })} /></label>
        <label><span className={label}>Type</span>
          <select className="field" value={f.direction} onChange={set("direction")}>
            <option value="debit">Money out</option><option value="credit">Money in</option>
          </select></label>
        <label><span className={label}>Date</span>
          <input className="field" type="date" required value={f.date} onChange={set("date")} /></label>
        <label className="col-span-2"><span className={label}>Category</span>
          <select className="field" value={f.category} onChange={set("category")}>
            {!txn && <option value="">Choose for me</option>}
            {categories.map((c) => <option key={c}>{c}</option>)}
          </select>
          {txn && <span className="mt-1 block text-xs text-slate-600">Changing this also applies to other {txn.merchant || "matching"} transactions, now and in future.</span>}
        </label>
        {error && <p role="alert" className="col-span-2 text-sm text-danger">{error}</p>}
        <div className="col-span-2 flex items-center justify-between gap-2 pt-1">
          {!txn ? <span /> : confirming ? (
            <button type="button" className="btn-danger" disabled={busy}
              onClick={() => run(() => api(`/api/transactions/${txn.id}`, "DELETE"), "Deleted")}>Yes, delete it</button>
          ) : (
            <button type="button" className="btn text-danger hover:bg-danger-soft" onClick={() => setConfirming(true)}>Delete</button>
          )}
          <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        </div>
      </form>
    </Modal>
  );
}
