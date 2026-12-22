import { Summary, fmtMonth, shiftMonth } from "../lib";

export default function MonthPicker({ summary: s, setMonth }: { summary: Summary; setMonth: (m: string) => void }) {
  const arrow = "flex h-9 w-9 items-center justify-center rounded-full text-lg text-slate-700 hover:bg-slate-100 disabled:opacity-30";
  return (
    <div className="flex items-center rounded-full border border-slate-300 bg-white p-0.5">
      <button className={arrow} aria-label="Previous month" disabled={s.month <= s.first_month} onClick={() => setMonth(shiftMonth(s.month, -1))}>‹</button>
      <span aria-live="polite" className="min-w-[130px] text-center text-sm font-medium">{fmtMonth(s.month)}</span>
      <button className={arrow} aria-label="Next month" disabled={s.month >= s.current_month} onClick={() => setMonth(shiftMonth(s.month, 1))}>›</button>
    </div>
  );
}
