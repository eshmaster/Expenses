import { useCallback, useEffect, useState } from "react";
import Anomalies from "./components/Anomalies";
import Budgets from "./components/Budgets";
import Dashboard from "./components/Dashboard";
import GmailCard, { SyncResult } from "./components/GmailCard";
import Recurring from "./components/Recurring";
import ReviewQueue from "./components/ReviewQueue";
import SecurityPanel from "./components/SecurityPanel";
import TransactionsPanel from "./components/TransactionsPanel";
import {
  Anomaly,
  AuthStatus,
  BudgetRow,
  Health,
  LlmStatus,
  Recurring as RecurringData,
  Summary,
  Txn,
  getJSON,
  sendJSON,
} from "./lib";

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [txns, setTxns] = useState<Txn[]>([]);
  const [review, setReview] = useState<Txn[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [budgets, setBudgets] = useState<BudgetRow[]>([]);
  const [recurring, setRecurring] = useState<RecurringData | null>(null);
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [parsingLlm, setParsingLlm] = useState(false);
  const [lastSync, setLastSync] = useState<SyncResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    const [t, r, s, a, b, rec] = await Promise.all([
      getJSON<Txn[]>("/api/transactions"),
      getJSON<Txn[]>("/api/transactions/review"),
      getJSON<Summary>("/api/dashboard/summary"),
      getJSON<Anomaly[]>("/api/anomalies"),
      getJSON<BudgetRow[]>("/api/budgets"),
      getJSON<RecurringData>("/api/recurring"),
    ]);
    setTxns(t);
    setReview(r);
    setSummary(s);
    setAnomalies(a);
    setBudgets(b);
    setRecurring(rec);
  }, []);

  useEffect(() => {
    getJSON<Health>("/api/health").then(setHealth).catch((e) => setError(String(e)));
    getJSON<AuthStatus>("/api/auth/status").then(setAuth).catch(() => {});
    getJSON<string[]>("/api/categories").then(setCategories).catch(() => {});
    getJSON<LlmStatus>("/api/gmail/llm-status").then(setLlm).catch(() => {});
    loadData().catch((e) => setError(String(e)));

    const params = new URLSearchParams(window.location.search);
    if (params.has("gmail_error")) setError(`Gmail: ${params.get("gmail_error")}`);
    if (params.has("gmail_connected") || params.has("gmail_error")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, [loadData]);

  const sync = async (months: number) => {
    setSyncing(true);
    setError(null);
    try {
      const res = await sendJSON<SyncResult>(`/api/gmail/sync?months=${months}`, "POST");
      setLastSync(res);
      await loadData();
    } catch (e) {
      setError(`Sync failed: ${e}`);
    } finally {
      setSyncing(false);
    }
  };

  const parseLlm = async () => {
    setParsingLlm(true);
    setError(null);
    setNotice(null);
    try {
      const r = await sendJSON<{
        created: number;
        skipped: number;
        errors: number;
        aborted?: boolean;
        remaining?: number;
      }>("/api/gmail/parse-llm", "POST");
      await loadData();
      if (r) {
        if (r.aborted) {
          setError(
            `AI parser stopped after ${r.errors} failed call(s). This usually means the OpenAI key has no quota — add billing/credits at platform.openai.com, then try again.`
          );
        } else {
          const more = r.remaining ? ` ${r.remaining} remaining — click again to continue.` : "";
          setNotice(
            `AI parse: ${r.created} new transaction(s), ${r.skipped} not a transaction, ${r.errors} error(s).${more}`
          );
        }
      }
    } catch (e) {
      setError(`AI parse failed: ${e}`);
    } finally {
      setParsingLlm(false);
    }
  };

  const disconnect = async () => {
    await sendJSON("/api/auth/disconnect", "POST");
    setLastSync(null);
    await Promise.all([
      getJSON<AuthStatus>("/api/auth/status").then(setAuth),
      loadData(),
    ]);
  };

  const encrypted = health?.database.encrypted;

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-slate-200 bg-card">
        <div className="mx-auto max-w-5xl px-6 py-4 flex items-center gap-2">
          <span className="inline-block h-6 w-6 rounded-md bg-accent" />
          <h1 className="text-lg font-semibold tracking-tight">Expenses</h1>
          <span className="ml-auto text-xs text-slate-400">
            {summary ? `${summary.month}` : ""}
          </span>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl px-6 py-10 space-y-6">
        {error && (
          <div className="rounded-card bg-red-50 px-4 py-3 text-sm text-money-out">{error}</div>
        )}
        {notice && (
          <div className="rounded-card bg-accent-soft px-4 py-3 text-sm text-accent-hover">
            {notice}
          </div>
        )}

        <Dashboard summary={summary} />

        <Anomalies items={anomalies} onMutated={loadData} />

        <ReviewQueue items={review} categories={categories} onMutated={loadData} />

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Budgets rows={budgets} categories={categories} onMutated={loadData} />
          <Recurring data={recurring} />
        </div>

        <GmailCard
          auth={auth}
          syncing={syncing}
          lastSync={lastSync}
          llm={llm}
          parsingLlm={parsingLlm}
          onSync={sync}
          onParseLlm={parseLlm}
          onDisconnect={disconnect}
        />

        <TransactionsPanel txns={txns} categories={categories} onMutated={loadData} />

        <SecurityPanel
          onWiped={async () => {
            await getJSON<AuthStatus>("/api/auth/status").then(setAuth);
            await loadData();
          }}
        />

        {/* System status footer */}
        <div className="rounded-card bg-card shadow-card p-4">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-slate-500">
            <StatusDot ok={health?.status === "ok"} label="API" />
            <StatusDot ok={!!health?.database.ok} label="Database" />
            <StatusDot
              ok={!!encrypted}
              label={
                encrypted
                  ? `SQLCipher ${health?.database.cipher_version?.split(" ")[0] ?? ""}`
                  : "DB not encrypted"
              }
            />
          </div>
        </div>
      </main>
    </div>
  );
}

function StatusDot({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={"inline-block h-2 w-2 rounded-full " + (ok ? "bg-accent" : "bg-slate-300")} />
      {label}
    </span>
  );
}
