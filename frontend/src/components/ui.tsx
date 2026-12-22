import { ReactNode, useEffect, useRef } from "react";
import { ICON, Txn, fmtDate, money, signed, SOURCE } from "../lib";

export function Card({ title, action, children, className = "" }: {
  title?: string; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={`card p-4 sm:p-5 ${className}`}>
      {title && (
        <div className="mb-4 flex min-h-[24px] items-center justify-between gap-3">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageTitle({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold tracking-tight">{children}</h1>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-sm text-sm text-slate-600">{children}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className: string }) {
  return <div aria-hidden className={`animate-pulse rounded-card bg-slate-200/70 ${className}`} />;
}

export function Banner({ tone, children, action }: {
  tone: "amber" | "red" | "green"; children: ReactNode; action?: ReactNode;
}) {
  const tones = {
    amber: "border-amber-200 bg-amber-50 text-amber-950",
    red: "border-red-200 bg-danger-soft text-red-900",
    green: "border-green-200 bg-green-50 text-green-950",
  };
  return (
    <div
      role={tone === "red" ? "alert" : "status"}
      className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-card border px-4 py-3 text-sm ${tones[tone]}`}
    >
      <div className="min-w-0 flex-1">{children}</div>
      {action}
    </div>
  );
}

export function Pill({ tone = "slate", children }: { tone?: "slate" | "amber" | "red"; children: ReactNode }) {
  const tones = {
    slate: "bg-slate-100 text-slate-700",
    amber: "bg-amber-100 text-amber-900",
    red: "bg-red-100 text-red-900",
  };
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>;
}

export function Bar({ value, label, tone = "accent" }: {
  value: number; label: string; tone?: "accent" | "amber" | "red" | "slate";
}) {
  const tones = { accent: "bg-accent", amber: "bg-amber-500", red: "bg-danger", slate: "bg-slate-400" };
  const pct = Math.max(0, Math.min(100, value * 100));
  return (
    <div role="progressbar" aria-label={label} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}
      className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div className={`h-full rounded-full ${tones[tone]}`} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function CategoryIcon({ category }: { category: string }) {
  return (
    <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-100 text-lg">
      {ICON[category] ?? ICON.Other}
    </span>
  );
}

export function Amount({ txn, base }: { txn: Txn; base: string }) {
  return (
    <div className="shrink-0 text-right tabular-nums">
      <div className={`text-[15px] font-semibold ${txn.direction === "credit" ? "text-accent" : ""}`}>{signed(txn)}</div>
      {txn.currency !== base && (
        <div className="text-xs text-slate-500">
          {txn.amount_base ? `≈ ${money(txn.amount_base, base)}` : "not converted"}
        </div>
      )}
    </div>
  );
}

export const describe = (t: Txn) =>
  [fmtDate(t.date), SOURCE[t.source], t.card_last4 && `•• ${t.card_last4}`].filter(Boolean).join(" · ");

export function CategorySelect({ value, categories, onChange, label, disabled }: {
  value: string; categories: string[]; onChange: (c: string) => void; label: string; disabled?: boolean;
}) {
  return (
    <select aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}
      className="min-h-[34px] max-w-[170px] cursor-pointer rounded-full border border-transparent bg-slate-100 px-3 text-xs font-medium text-slate-700 hover:border-slate-300 disabled:opacity-50">
      {categories.map((c) => <option key={c}>{c}</option>)}
    </select>
  );
}

/** Native <dialog>: focus trapping, Escape and backdrop come for free. */
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className="w-[calc(100%-2rem)] max-w-md rounded-card p-0 shadow-xl backdrop:bg-slate-900/40">
      <div className="p-5">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close"
            className="-mr-2 flex h-9 w-9 items-center justify-center rounded-full text-slate-600 hover:bg-slate-100">✕</button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
