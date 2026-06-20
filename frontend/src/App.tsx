import { useCallback, useEffect, useState } from "react";

type Health = {
  status: string;
  app: string;
  database: { ok: boolean; encrypted: boolean; cipher_version?: string; error?: string };
};

type AuthStatus = { connected: boolean; email?: string; scopes?: string };

type Message = {
  id: string;
  from: string | null;
  subject: string | null;
  date: string | null;
  processed: boolean;
};

type SyncResult = { connected: boolean; email?: string; fetched: number; new: number };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [syncing, setSyncing] = useState(false);
  const [lastSync, setLastSync] = useState<SyncResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAuth = useCallback(async () => {
    const r = await fetch("/api/auth/status");
    setAuth(await r.json());
  }, []);

  const loadMessages = useCallback(async () => {
    const r = await fetch("/api/gmail/messages");
    if (r.ok) setMessages(await r.json());
  }, []);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then(setHealth)
      .catch((e) => setError(String(e)));
    loadAuth().catch((e) => setError(String(e)));
    loadMessages().catch(() => {});

    // Clean up the ?gmail_connected=1 / ?gmail_error=... the callback adds.
    const params = new URLSearchParams(window.location.search);
    if (params.has("gmail_error")) setError(`Gmail: ${params.get("gmail_error")}`);
    if (params.has("gmail_connected") || params.has("gmail_error")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, [loadAuth, loadMessages]);

  const sync = async () => {
    setSyncing(true);
    setError(null);
    try {
      const r = await fetch("/api/gmail/sync", { method: "POST" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setLastSync(await r.json());
      await loadMessages();
    } catch (e) {
      setError(`Sync failed: ${e}`);
    } finally {
      setSyncing(false);
    }
  };

  const disconnect = async () => {
    await fetch("/api/auth/disconnect", { method: "POST" });
    setMessages([]);
    setLastSync(null);
    await loadAuth();
  };

  const encrypted = health?.database.encrypted;
  const connected = auth?.connected;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-slate-200 bg-card">
        <div className="mx-auto max-w-5xl px-6 py-4 flex items-center gap-2">
          <span className="inline-block h-6 w-6 rounded-md bg-accent" />
          <h1 className="text-lg font-semibold tracking-tight">Expenses</h1>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl px-6 py-10 space-y-6">
        {error && (
          <div className="rounded-card bg-red-50 px-4 py-3 text-sm text-money-out">
            {error}
          </div>
        )}

        {/* Gmail connection */}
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
              {connected && auth?.scopes && (
                <p className="mt-1 text-xs text-slate-400 break-all">scope: {auth.scopes}</p>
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
                    onClick={sync}
                    disabled={syncing}
                    className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                  >
                    {syncing ? "Syncing…" : "Sync now"}
                  </button>
                  <button
                    onClick={disconnect}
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
              Last sync: fetched {lastSync.fetched}, {lastSync.new} new.
            </p>
          )}
        </div>

        {/* Fetched messages (metadata only — no bodies stored) */}
        {connected && (
          <div className="rounded-card bg-card shadow-card p-6">
            <h2 className="text-sm font-medium text-slate-500">
              Fetched messages{" "}
              <span className="text-slate-400">({messages.length})</span>
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              Headers only — message bodies are never stored. Parsing comes in Phase 3.
            </p>
            {messages.length === 0 ? (
              <p className="mt-4 text-sm text-slate-400">
                No messages yet. Hit “Sync now”.
              </p>
            ) : (
              <ul className="mt-4 divide-y divide-slate-100">
                {messages.map((m) => (
                  <li key={m.id} className="py-3">
                    <div className="flex items-baseline justify-between gap-4">
                      <span className="truncate text-sm font-medium text-slate-800">
                        {m.subject || "(no subject)"}
                      </span>
                      <span className="shrink-0 text-xs tabular-nums text-slate-400">
                        {m.date ? new Date(m.date).toLocaleDateString() : ""}
                      </span>
                    </div>
                    <p className="truncate text-xs text-slate-500">{m.from}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* System status */}
        <div className="rounded-card bg-card shadow-card p-6">
          <h2 className="text-sm font-medium text-slate-500">System status</h2>
          {!health ? (
            <p className="mt-3 text-sm text-slate-400">Checking…</p>
          ) : (
            <div className="mt-4 space-y-3">
              <Row label="API">
                <Badge ok={health.status === "ok"}>{health.status}</Badge>
              </Row>
              <Row label="Database">
                <Badge ok={!!health.database.ok}>
                  {health.database.ok ? "connected" : "unavailable"}
                </Badge>
              </Row>
              <Row label="Encryption at rest">
                <Badge ok={!!encrypted}>
                  {encrypted
                    ? `SQLCipher ${health.database.cipher_version?.split(" ")[0] ?? ""}`
                    : "not encrypted"}
                </Badge>
              </Row>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-sm text-slate-600">{label}</span>
      {children}
    </div>
  );
}

function Badge({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span
      className={
        "rounded-full px-2.5 py-0.5 text-xs font-medium " +
        (ok ? "bg-accent-soft text-accent-hover" : "bg-red-50 text-money-out")
      }
    >
      {children}
    </span>
  );
}
