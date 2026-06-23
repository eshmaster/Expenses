import { useState } from "react";
import { AuditEntry, getJSON, sendJSON } from "../lib";

export default function SecurityPanel({ onWiped }: { onWiped: () => void }) {
  const [audit, setAudit] = useState<AuditEntry[] | null>(null);
  const [showAudit, setShowAudit] = useState(false);
  const [confirmText, setConfirmText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAudit = async () => {
    setShowAudit((s) => !s);
    if (!audit) setAudit(await getJSON<AuditEntry[]>("/api/audit"));
  };

  const wipe = async () => {
    if (confirmText !== "DELETE") return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await sendJSON<{ counts: Record<string, number> }>("/api/data/delete", "POST", {
        confirm: "DELETE",
      });
      const total = r ? Object.values(r.counts).reduce((a, b) => a + b, 0) : 0;
      setMsg(`Deleted ${total} record(s). Gmail disconnected.`);
      setConfirmText("");
      setAudit(null);
      onWiped();
    } catch (e) {
      setMsg(`Failed: ${e}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-card bg-card p-6 shadow-card">
      <h2 className="text-sm font-medium text-slate-500">Security &amp; data</h2>

      <button
        onClick={loadAudit}
        className="mt-3 text-sm font-medium text-accent-hover hover:underline"
      >
        {showAudit ? "Hide audit log" : "View audit log"}
      </button>

      {showAudit && audit && (
        <div className="mt-3 max-h-56 overflow-y-auto rounded-xl border border-slate-100">
          <table className="w-full text-xs">
            <tbody>
              {audit.length === 0 && (
                <tr>
                  <td className="px-3 py-2 text-slate-400">No actions recorded yet.</td>
                </tr>
              )}
              {audit.map((a) => (
                <tr key={a.id} className="border-b border-slate-50 last:border-0">
                  <td className="whitespace-nowrap px-3 py-1.5 text-slate-400">
                    {a.ts ? new Date(a.ts).toLocaleString() : ""}
                  </td>
                  <td className="px-3 py-1.5 font-medium text-slate-600">{a.action}</td>
                  <td className="px-3 py-1.5 text-right tabular-nums text-slate-400">
                    {a.status_code ?? ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Danger zone */}
      <div className="mt-5 rounded-xl border border-red-200 bg-red-50/40 p-4">
        <h3 className="text-sm font-semibold text-money-out">Danger zone</h3>
        <p className="mt-1 text-xs text-slate-500">
          Permanently delete all transactions, fetched emails, budgets, learned categories, and the
          stored Gmail token. This cannot be undone. Type <code className="font-mono">DELETE</code> to
          confirm.
        </p>
        <div className="mt-3 flex items-center gap-2">
          <input
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            placeholder="DELETE"
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-sm"
          />
          <button
            onClick={wipe}
            disabled={busy || confirmText !== "DELETE"}
            className="rounded-lg bg-money-out px-4 py-1.5 text-sm font-medium text-white hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? "Deleting…" : "Delete all data"}
          </button>
        </div>
        {msg && <p className="mt-2 text-xs text-slate-600">{msg}</p>}
      </div>
    </div>
  );
}
