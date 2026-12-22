import { useCallback, useEffect, useRef, useState } from "react";
import Overview from "./components/Overview";
import Plan from "./components/Plan";
import Review, { reviewItems } from "./components/Review";
import Settings from "./components/Settings";
import Transactions from "./components/Transactions";
import TxnEditor from "./components/TxnEditor";
import { Banner, Skeleton } from "./components/ui";
import { Anomaly, ApiError, Auth, Budget, GmailStatus, Recurring, Summary, Txn, api } from "./lib";

export type AppData = {
  auth: Auth; gmail: GmailStatus; txns: Txn[]; summary: Summary; anomalies: Anomaly[];
  budgets: Budget[]; recurring: Recurring; categories: string[];
};
export type Job = { kind: "sync" | "ai"; done: number; total: number };
type Step = { created: number; remaining: number; failed: number; wait?: number; processed?: number; skipped?: number; stopped?: boolean; truncated?: boolean };
const PER_MINUTE = 90; // Gmail's limit, roughly
type Notice = { tone: "green" | "red"; text: string };

const VIEWS = [
  ["overview", "Overview", "◔"], ["transactions", "Transactions", "≡"], ["review", "Review", "✓"],
  ["plan", "Plan", "◎"], ["settings", "Settings", "⚙"],
] as const;

const viewFromHash = () => {
  const v = window.location.hash.slice(1);
  return VIEWS.some(([id]) => id === v) ? v : "overview";
};

export default function App() {
  const [data, setData] = useState<AppData | null>(null);
  const [view, setView] = useState(viewFromHash);
  const [month, setMonth] = useState("");
  const [category, setCategory] = useState("");
  const [editor, setEditor] = useState<Txn | "new" | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const latest = useRef(0);
  // Read at call time: a long sync must reload the month on screen now, not the
  // one that was showing when it started.
  const shown = useRef(month);
  shown.current = month;

  const load = useCallback(async () => {
    const run = ++latest.current;
    const q = shown.current ? `?month=${shown.current}` : "";
    const [auth, gmail, txns, summary, anomalies, budgets, recurring, categories] = await Promise.all([
      api<Auth>("/api/auth/status"), api<GmailStatus>("/api/gmail/status"), api<Txn[]>("/api/transactions"),
      api<Summary>(`/api/dashboard/summary${q}`), api<Anomaly[]>("/api/anomalies"), api<Budget[]>(`/api/budgets${q}`),
      api<Recurring>("/api/recurring"), api<string[]>("/api/categories"),
    ]);
    // Clicking quickly through months: only the newest answer counts.
    if (run === latest.current) setData({ auth, gmail, txns, summary, anomalies, budgets, recurring, categories });
  }, []);

  const fail = (e: unknown) => setNotice({ tone: "red", text: (e as Error).message });

  useEffect(() => { load().catch(fail); }, [load, month]);
  useEffect(() => {
    const onHash = () => { setView(viewFromHash()); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", onHash);
    const params = new URLSearchParams(window.location.search);
    if (params.has("gmail_connected")) setNotice({ tone: "green", text: "Gmail connected. Sync to bring in your receipts." });
    if (params.has("gmail_error")) setNotice({ tone: "red", text: "Gmail wasn't connected. You can try again from Settings." });
    if (params.size) window.history.replaceState({}, "", window.location.pathname + window.location.hash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => {
    if (notice?.tone !== "green") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);

  const go = (to: string, cat = "") => { setCategory(cat); window.location.hash = to; };

  /** Make a change, then refresh. Reports failure instead of losing it. */
  const change = async (work: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    try {
      await work();
      await load();
      if (done) setNotice({ tone: "green", text: done });
      return true;
    } catch (e) {
      fail(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  /** Sync and AI run in small server steps; repeat until nothing is left. */
  const runJob = async (kind: Job["kind"], url: string) => {
    setNotice(null);
    setJob({ kind, done: 0, total: 0 });
    let created = 0, done = 0, failed = 0, stopped = false, truncated = false;
    try {
      for (;;) {
        const r = await api<Step>(url, "POST");
        created += r.created;
        failed += r.failed;
        done += r.processed ?? r.created + (r.skipped ?? 0);
        stopped ||= !!r.stopped;
        truncated ||= !!r.truncated;
        setJob({ kind, done, total: done + r.remaining });
        if (!r.remaining) break;
        if (r.created) await load();
        if (r.wait) await new Promise((next) => setTimeout(next, r.wait! * 1000));
      }
      const found = created > 0 ? `${created} new ${created === 1 ? "transaction" : "transactions"} found.` : "You're up to date.";
      setNotice(stopped
        ? { tone: "red", text: "The AI service refused the requests. Check that the key in .env is valid and has credit." }
        : { tone: "green", text: found + (failed ? ` ${failed} emails couldn't be read and will be retried.` : "") + (truncated ? " There are more emails than one sync covers; try a shorter period." : "") });
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) fail(e); // 409: the banner explains it
    } finally {
      await load().catch(fail);
      setJob(null);
    }
  };
  // Finish a longer sync that was interrupted rather than starting a short one.
  const sync = (months: number) => { const m = Math.max(months, data?.gmail.sync_left ? data.gmail.sync_months : 0); return runJob("sync", `/api/gmail/sync?months=${m}`); };

  const reviewCount = data ? reviewItems(data.txns, data.anomalies).length : 0;
  const canSync = data?.auth.connected && !data.auth.needs_reconnect;
  const first = data && data.txns.length === 0;

  return (
    <div className="min-h-screen pb-24 md:pb-10">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-3">Skip to content</a>
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4 sm:px-6">
          <span className="flex items-center gap-2 font-semibold tracking-tight">
            <svg aria-hidden viewBox="0 0 28 28" className="h-7 w-7"><rect width="28" height="28" rx="8" fill="#15803d" /><path d="M8 18.5v-4M14 18.5v-9M20 18.5v-6.5" stroke="#fff" strokeWidth="3" strokeLinecap="round" /></svg>
            Expenses
          </span>
          <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 flex border-t border-slate-200 bg-white px-1 pb-[env(safe-area-inset-bottom)] md:static md:gap-1 md:border-0 md:p-0">
            {VIEWS.map(([id, label, icon]) => (
              <a key={id} href={`#${id}`} aria-current={view === id ? "page" : undefined}
                onClick={() => setCategory("")}
                className={`relative flex min-h-[58px] flex-1 flex-col items-center justify-center rounded-full text-[11px] font-medium md:min-h-[38px] md:flex-none md:flex-row md:px-4 md:text-sm ${view === id ? "text-accent md:bg-accent-soft md:text-accent-hover" : "text-slate-600 hover:text-slate-900 md:hover:bg-slate-100"}`}>
                <span aria-hidden className="text-lg leading-6 md:hidden">{icon}</span>{label}
                {id === "review" && reviewCount > 0 && (
                  <span className="absolute right-1/2 top-1 translate-x-6 rounded-full bg-amber-200 px-1.5 text-[11px] font-semibold leading-5 text-amber-950 md:static md:ml-1.5 md:translate-x-0" aria-label={`${reviewCount} to review`}>{reviewCount}</span>
                )}
              </a>
            ))}
          </nav>
          {canSync && <button className="btn-quiet ml-auto" disabled={!!job} onClick={() => sync(1)}>{job ? "Syncing…" : "Sync"}</button>}
        </div>
      </header>

      <main id="main" className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6">
        {notice && <Banner tone={notice.tone} action={<button className="font-medium underline" onClick={() => { setNotice(null); if (!data) load().catch(fail); }}>{data ? "Dismiss" : "Try again"}</button>}>{notice.text}</Banner>}
        {job && (
          <Banner tone="green">
            {job.kind === "sync" ? "Reading your receipts and bank alerts" : "Checking unfamiliar emails with AI"}
            {job.total > 0 && <span className="tabular-nums"> · {job.done} of {job.total}</span>}{job.total - job.done > PER_MINUTE ? `, about ${Math.ceil((job.total - job.done) / PER_MINUTE)} min left (Gmail limits the speed)` : ""}. Totals fill in as it goes; keep this page open.
          </Banner>
        )}
        {data?.auth.needs_reconnect && (
          <Banner tone="amber" action={<a className="btn-primary" href="/api/auth/google/login">Reconnect Gmail</a>}>
            <strong className="font-semibold">Google signed you out,</strong> so new spending isn't coming in.
          </Banner>
        )}
        {!data ? (!notice && (
          <div aria-busy="true" aria-label="Loading" className="space-y-4">
            <Skeleton className="h-9 w-40" />
            <div className="grid gap-4 lg:grid-cols-5"><Skeleton className="h-64 lg:col-span-2" /><Skeleton className="h-64 lg:col-span-3" /></div>
            <Skeleton className="h-80" />
          </div>
        )) : (
          <>
            {data.gmail.sync_left > 0 && canSync && !job && (
              <Banner tone="amber" action={<button className="btn-primary" onClick={() => sync(data.gmail.sync_months)}>Continue</button>}>
                {data.gmail.sync_left} emails are still unread, so earlier months are incomplete.
              </Banner>
            )}
            {data.gmail.outdated > 0 && !data.gmail.sync_left && canSync && !job && (
              <Banner tone="amber" action={<button className="btn-primary" onClick={() => sync(6)}>Update</button>}>
                Receipt reading has improved. Update to correct earlier transactions; your own edits are kept.
              </Banner>
            )}
            {view === "overview" && reviewCount > 0 && (
              <Banner tone="amber" action={<button className="font-semibold underline" onClick={() => go("review")}>Review</button>}>
                {reviewCount} {reviewCount === 1 ? "transaction needs" : "transactions need"} a quick look.
              </Banner>
            )}
            {view === "overview" && (first ? (
              <section className="card px-6 py-14 text-center">
                <h1 className="text-2xl font-semibold tracking-tight">See where your money goes</h1>
                <p className="mx-auto mt-2 max-w-md text-slate-600">Connect Gmail and Expenses turns your receipts and bank alerts into a spending overview. Everything stays encrypted on this computer.</p>
                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  {canSync ? <button className="btn-primary" disabled={!!job} onClick={() => sync(6)}>Find my receipts</button> : <a className="btn-primary" href="/api/auth/google/login">Connect Gmail</a>}
                  <button className="btn-quiet" onClick={() => setEditor("new")}>Add one myself</button>
                </div>
              </section>
            ) : <Overview data={data} setMonth={setMonth} go={go} />)}
            {view === "transactions" && (
              <Transactions data={data} category={category} setCategory={setCategory} onAdd={() => setEditor("new")} onEdit={setEditor}
                onCategory={(t, c) => change(() => api(`/api/transactions/${t.id}`, "PATCH", { category: c }), `${t.merchant ?? "This"} is now ${c}`)} />
            )}
            {view === "review" && <Review data={data} busy={busy} onEdit={setEditor} onResolve={(t, c) => change(() => api(`/api/transactions/${t.id}`, "PATCH", c))} />}
            {view === "plan" && <Plan data={data} onSetBudget={(c, limit) => change(() => api(`/api/budgets/${encodeURIComponent(c)}`, "PUT", { limit }))} />}
            {view === "settings" && (
              <Settings data={data} job={job} onSync={sync} onAi={() => runJob("ai", "/api/gmail/parse-llm")}
                onDisconnect={() => change(() => api("/api/auth/disconnect", "POST"), "Gmail disconnected")} onWiped={() => change(async () => {}, "Everything was deleted")} />
            )}
          </>
        )}
      </main>

      {editor && data && (
        <TxnEditor txn={editor === "new" ? undefined : editor} categories={data.categories} base={data.summary.base_currency} onClose={() => setEditor(null)}
          onSaved={(text) => { setEditor(null); change(async () => {}, text); }} />
      )}
    </div>
  );
}
