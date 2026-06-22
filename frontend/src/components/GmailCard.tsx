import { AuthStatus } from "../lib";

export type SyncResult = {
  connected: boolean;
  new?: number;
  parsed?: number;
  unmatched?: number;
  errors?: number;
  created?: number;
};

export default function GmailCard({
  auth,
  syncing,
  lastSync,
  onSync,
  onDisconnect,
}: {
  auth: AuthStatus | null;
  syncing: boolean;
  lastSync: SyncResult | null;
  onSync: () => void;
  onDisconnect: () => void;
}) {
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
              <button
                onClick={onSync}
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
          Last sync: {lastSync.new ?? 0} new emails ·{" "}
          <span className="font-medium text-accent-hover">{lastSync.created ?? 0}</span> transactions ·{" "}
          {lastSync.unmatched ?? 0} unmatched
          {lastSync.errors ? ` · ${lastSync.errors} errors` : ""}.
        </p>
      )}
    </div>
  );
}
