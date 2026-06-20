import { useEffect, useState } from "react";

type Health = {
  status: string;
  app: string;
  database: {
    ok: boolean;
    encrypted: boolean;
    cipher_version?: string;
    error?: string;
  };
};

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(setHealth)
      .catch((e) => setError(String(e)));
  }, []);

  const encrypted = health?.database.encrypted;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-slate-200 bg-card">
        <div className="mx-auto max-w-5xl px-6 py-4 flex items-center gap-2">
          <span className="inline-block h-6 w-6 rounded-md bg-accent" />
          <h1 className="text-lg font-semibold tracking-tight">Expenses</h1>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl px-6 py-10">
        <div className="rounded-card bg-card shadow-card p-6">
          <h2 className="text-sm font-medium text-slate-500">System status</h2>

          {error && (
            <p className="mt-3 text-sm text-money-out">
              Backend not reachable: {error}
            </p>
          )}

          {!error && !health && (
            <p className="mt-3 text-sm text-slate-400">Checking…</p>
          )}

          {health && (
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

          <p className="mt-6 text-xs text-slate-400">
            Phase 1 scaffold — encrypted DB + API + React shell.
          </p>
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
