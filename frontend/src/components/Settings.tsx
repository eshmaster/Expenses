import { useState } from "react";
import type { AppData, Job } from "../App";
import { AuditEntry, api } from "../lib";
import { Card, PageTitle, Pill } from "./ui";

const RANGES = [[1, "1 month"], [3, "3 months"], [6, "6 months"], [12, "1 year"]] as const;

export default function Settings({ data, job, onSync, onAi, onDisconnect, onWiped }: {
  data: AppData; job: Job | null; onSync: (months: number) => void; onAi: () => void; onDisconnect: () => void; onWiped: () => void;
}) {
  const { auth, gmail } = data;
  const [months, setMonths] = useState(6);
  const [audit, setAudit] = useState<AuditEntry[] | null>(null);
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");

  const attempt = async (work: () => Promise<void>) => {
    setError("");
    try { await work(); } catch (e) { setError((e as Error).message); }
  };

  return (
    <>
      <PageTitle>Settings</PageTitle>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Card title="Gmail" action={auth.connected && (auth.needs_reconnect ? <Pill tone="red">Signed out</Pill> : <Pill>Read-only</Pill>)}>
          {!auth.connected || auth.needs_reconnect ? (
            <>
              <p className="text-sm text-slate-600">
                {auth.needs_reconnect ? "Google ended the sign-in. Your data is safe; reconnect to keep syncing."
                  : "Expenses finds receipts and bank alerts for you. It can only read email, never send, change or delete it."}
              </p>
              <a className="btn-primary mt-4" href="/api/auth/google/login">{auth.connected ? "Reconnect Gmail" : "Connect Gmail"}</a>
            </>
          ) : (
            <>
              <p className="text-sm">Connected as <span className="break-all font-medium">{auth.email}</span></p>
              <div className="mt-4 flex flex-wrap items-end gap-2">
                <label className="text-sm font-medium text-slate-700">Look back
                  <select className="field mt-1" value={months} disabled={!!job} onChange={(e) => setMonths(Number(e.target.value))}>
                    {RANGES.map(([m, l]) => <option key={m} value={m}>{l}</option>)}
                  </select>
                </label>
                <button className="btn-primary min-h-[40px]" disabled={!!job} onClick={() => onSync(months)}>{job?.kind === "sync" ? "Syncing…" : "Sync now"}</button>
                <button className="btn-quiet min-h-[40px]" disabled={!!job} onClick={onDisconnect}>Disconnect</button>
              </div>
            </>
          )}
        </Card>

        <Card title="AI for unfamiliar emails">
          <p className="text-sm text-slate-600">
            Known banks and shops are read on this computer. For the rest, {gmail.ai_provider === "openai" ? "OpenAI" : "Anthropic"} can
            help. Names, addresses, card and phone numbers and links are removed first.
          </p>
          {gmail.ai_configured ? (
            <button className="btn-quiet mt-4" disabled={!!job || !gmail.for_ai || !auth.connected || auth.needs_reconnect} onClick={onAi}>
              {gmail.for_ai ? `Check ${gmail.for_ai} ${gmail.for_ai === 1 ? "email" : "emails"}` : "Nothing to check"}
            </button>
          ) : <p className="mt-3 text-sm">Add an API key to <code>.env</code> to turn this on.</p>}
        </Card>

        <Card title="Activity log">
          <p className="text-sm text-slate-600">Every change to your data, with no amounts or names.</p>
          <button className="link mt-3" aria-expanded={!!audit} onClick={() => (audit ? setAudit(null) : attempt(async () => setAudit(await api("/api/audit"))))}>
            {audit ? "Hide" : "Show log"}
          </button>
          {audit && (
            <div className="mt-3 max-h-64 overflow-auto rounded-xl border border-slate-200" tabIndex={0} aria-label="Activity log">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-slate-50 text-slate-600"><tr><th scope="col" className="px-3 py-2">When</th><th scope="col" className="px-3 py-2">Action</th><th scope="col" className="px-3 py-2">Result</th></tr></thead>
                <tbody>
                  {audit.map((a) => (
                    <tr key={a.id} className="border-t border-slate-100">
                      <td className="whitespace-nowrap px-3 py-1.5 tabular-nums text-slate-600">{a.ts && new Date(`${a.ts}Z`).toLocaleString("en-GB")}</td>
                      <td className="px-3 py-1.5">{a.action}</td><td className="px-3 py-1.5 tabular-nums">{a.status_code ?? "OK"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="Delete everything">
          <p className="text-sm text-slate-600">Removes all transactions, budgets, learned categories and the Gmail sign-in from this computer. This can't be undone.</p>
          <form className="mt-4 flex flex-wrap items-end gap-2" onSubmit={(e) => {
            e.preventDefault();
            attempt(async () => { await api("/api/data/delete", "POST", { confirm }); setConfirm(""); onWiped(); });
          }}>
            <label className="text-sm font-medium text-slate-700">Type DELETE to confirm
              <input className="field mt-1" autoComplete="off" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
            </label>
            <button className="btn-danger min-h-[40px]" disabled={confirm !== "DELETE"}>Delete all data</button>
          </form>
          {error && <p role="alert" className="mt-3 text-sm text-danger">{error}</p>}
        </Card>
      </div>
    </>
  );
}
