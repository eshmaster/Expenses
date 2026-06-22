import { useState } from "react";
import { AuthStatus, LlmStatus } from "../lib";

export type SyncResult = {
  connected: boolean;
  fetched?: number;
  new?: number;
  parsed?: number;
  unmatched?: number;
  errors?: number;
  created?: number;
};

const RANGES = [
  { months: 1, label: "Last 1 month" },
  { months: 3, label: "Last 3 months" },
  { months: 6, label: "Last 6 months" },
  { months: 12, label: "Last 12 months" },
];

export default function GmailCard({
  auth,
  syncing,
  lastSync,
  llm,
  parsingLlm,
  onSync,
  onParseLlm,
  onDisconnect,
}: {
  auth: AuthStatus | null;
  syncing: boolean;
  lastSync: SyncResult | null;
  llm: LlmStatus | null;
  parsingLlm: boolean;
  onSync: (months: number) => void;
  onParseLlm: () => void;
  onDisconnect: () => void;
}) {
  const [months, setMonths] = useState(6);
  const connected = auth?.connected;
  return (
    <div className="rounded-card bg-card shadow-card p-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-sm font-medium text-slate-500">Gmail (read-only)</h2>
          {connected ? (
            <p className="mt-1 text-sm text-slate-700">
              Connected as <span className="font-medium">{auth?.email}</span>
            </p>
          ) : (
            <p className="mt-1 text-sm text-slate-500">
              Not connected. The app requests read-only access only.
            </p>
          )}
        </div>
        <div className="flex shrink-0 gap-2">
          {!connected ? (
            <a
              href="/api/auth/google/login"
              className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
            >
              Connect Gmail
            </a>
          ) : (
            <>
              <select
                value={months}
                disabled={syncing}
                onChange={(e) => setMonths(Number(e.target.value))}
                className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-sm text-slate-600 focus:border-accent focus:outline-none disabled:opacity-60"
              >
                {RANGES.map((r) => (
                  <option key={r.months} value={r.months}>
                    {r.label}
                  </option>
                ))}
              </select>
              <button
                onClick={() => onSync(months)}
                disabled={syncing}
                className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
              >
                {syncing ? "Syncing…" : "Sync now"}
              </button>
              <button
                onClick={onDisconnect}
                className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"
              >
                Disconnect
              </button>
            </>
          )}
        </div>
      </div>
      {lastSync && (
        <p className="mt-4 text-sm text-slate-600">
          Last sync: scanned {lastSync.fetched ?? 0} · {lastSync.new ?? 0} new ·{" "}
          <span className="font-medium text-accent-hover">{lastSync.created ?? 0}</span> transactions ·{" "}
          {lastSync.unmatched ?? 0} unmatched
          {lastSync.errors ? ` · ${lastSync.errors} errors` : ""}.
        </p>
      )}

      {connected && (
        <div className="mt-4 flex items-center gap-3 border-t border-slate-100 pt-4">
          <button
            onClick={onParseLlm}
            disabled={parsingLlm || !llm?.configured}
            className="rounded-lg border border-accent px-3 py-1.5 text-sm font-medium text-accent-hover hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-50"
          >
            {parsingLlm ? "Parsing receipts…" : "Parse receipts with AI"}
          </button>
          <span className="text-xs text-slate-400">
            {llm?.configured
              ? `Runs the ${llm.provider} LLM over unmatched emails (PII redacted first).`
              : "Set an LLM API key in .env to enable the AI receipt parser."}
          </span>
        </div>
      )}
    </div>
  );
}
