"use client";
import type { AppState } from "@/lib/types";

function Meter({ label, used, max }: { label: string; used: number; max: number }) {
  const pct = Math.min(100, (used / max) * 100);
  return (
    <div className="meter">
      <div className="row"><span>{label}</span><span>{used.toLocaleString()} / {max.toLocaleString()}</span></div>
      <div className="bar" role="progressbar" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={max}>
        <i className={pct > 75 ? "hot" : ""} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function MandatePanel({
  state, busy, onRevoke, onReset, onNaive,
}: { state: AppState; busy: boolean; onRevoke: () => void; onReset: () => void; onNaive: (v: boolean) => void }) {
  const m = state.mandate;
  const exp = new Date(m.expires_at);
  const expText = isNaN(exp.getTime()) ? m.expires_at : exp.toUTCString().replace(" GMT", " UTC");
  return (
    <div className="panel">
      <span className="label">Mandate (set by the owner)</span>
      <div className="key"><span>Agent session key</span><span className={`pill ${m.revoked ? "dead" : "live"}`}>{m.revoked ? "Revoked" : "Active"}</span></div>
      <Meter label="Spent today" used={m.spent_today} max={m.daily_cap} />
      {state.vendors.map((v) => <Meter key={v.id} label={`${v.name.split(",")[0]}, this month`} used={v.spent_month} max={v.monthly_cap} />)}
      <div className="mono" style={{ color: "var(--ink-2)", marginBottom: 12 }}>
        Auto-pay up to {m.auto_limit.toLocaleString()} · hard cap {m.hard_cap.toLocaleString()} per payment · expires {expText}
      </div>
      <button type="button" className="btn danger" onClick={onRevoke} disabled={busy || m.revoked}>Revoke agent</button>
      <label className="opt">
        <input type="checkbox" checked={state.agent.naive} onChange={(e) => onNaive(e.target.checked)} disabled={busy} />
        <span>Simulate a fooled agent (it obeys instructions hidden in invoices)</span>
      </label>
      <button type="button" className="btn ghost" onClick={onReset} disabled={busy || state.mode === "chain"} title={state.mode === "chain" ? "Reset works in simulation mode only" : undefined}>Reset demo</button>
    </div>
  );
}
