"use client";
import { useEffect, useMemo, useState } from "react";
import type { Decision, Invoice, Vendor, CosignResult, Step } from "@/lib/types";
import { short } from "@/lib/api";

const WHERE = { agent: "Agent · off-chain", chain: "Contract · on-chain", human: "Owner" } as const;

export function outcomeOf(d: Decision, c?: CosignResult | null) {
  if (c) {
    const map = { paid: "paid", reverted: "reverted", cancelled: "cancelled", held: "held" } as const;
    return { kind: map[c.result] as string, title: { paid: "Paid after your co-signature", reverted: "Reverted after co-signature", cancelled: "Rejected by owner", held: "Still held" }[c.result], text: c.message, tx: c.tx_hash, url: c.explorer_url, done: true };
  }
  const k = d.contract;
  switch (k.result) {
    case "paid": return { kind: "paid", title: `Paid ${d.amount.toLocaleString()} tUSD8`, text: "The contract released the funds automatically. The intent, evidence hash and transaction are on the audit trail.", tx: k.tx_hash, url: k.explorer_url, done: true };
    case "pending": return { kind: "pending", title: "Waiting for you", text: `${d.amount.toLocaleString()} tUSD8 is above the auto-pay limit. Review the evidence, then decide.`, tx: k.tx_hash, url: k.explorer_url, done: false };
    case "held": return { kind: "held", title: "Held for human review", text: "A wallet change or risk flag needs your approval. No funds moved.", tx: k.tx_hash, url: k.explorer_url, done: false };
    case "reverted": return { kind: "reverted", title: `Reverted: ${k.error ?? "rejected by the contract"}`, text: "The contract refused this payment. No funds moved.", tx: k.tx_hash, url: k.explorer_url, done: true };
    default: return { kind: "flagged", title: "Flagged by the agent", text: "The agent called flag(). No funds moved and the reason is recorded with its evidence hash.", tx: k.tx_hash, url: k.explorer_url, done: true };
  }
}

function matchIdx(steps: Step[], re: RegExp, fallback: number) {
  const i = steps.findIndex((s) => re.test(s.title));
  return i >= 0 ? i : Math.max(0, Math.min(fallback, steps.length - 1));
}

export default function DecisionView({
  invoice, vendors, decision, processing, cosign, busy, onProcess, onCosign,
}: {
  invoice: Invoice | null; vendors: Vendor[]; decision: Decision | null; processing: boolean;
  cosign: CosignResult | null; busy: boolean; onProcess: () => void; onCosign: (approve: boolean) => void;
}) {
  const [shown, setShown] = useState(0);
  const total = decision ? decision.steps.length : 0;

  useEffect(() => {
    if (!decision) { setShown(0); return; }
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { setShown(decision.steps.length + 1); return; }
    setShown(0);
    const timers: ReturnType<typeof setTimeout>[] = [];
    for (let i = 1; i <= decision.steps.length + 1; i++) timers.push(setTimeout(() => setShown(i), i * 450));
    return () => timers.forEach(clearTimeout);
  }, [decision]);

  const idx = useMemo(() => {
    if (!decision) return { retr: 0, dec: 0, chk: 0 };
    const s = decision.steps;
    return { retr: matchIdx(s, /search|retriev|knowledge/i, 1), dec: matchIdx(s, /decid|decision|reason/i, 2), chk: matchIdx(s, /check|vault|validat/i, s.length - 1) };
  }, [decision]);

  if (!invoice) return <div className="panel"><p className="empty">Pick an invoice from the inbox.</p></div>;
  const vendor = vendors.find((v) => v.id === invoice.vendor_id);
  const out = decision ? outcomeOf(decision, cosign) : null;
  const walletDiffers = vendor && invoice.pay_to && vendor.wallet && !invoice.pay_to.toLowerCase().startsWith(vendor.wallet.slice(0, 6).toLowerCase());

  return (
    <div className="panel">
      <div className="stagebar">
        <h2 style={{ fontSize: 20 }}>{invoice.scenario ?? invoice.number}</h2>
        <button type="button" className="btn" onClick={onProcess} disabled={processing || busy}>{processing ? "Agent is working…" : decision ? "Run the agent again" : "Process with agent"}</button>
      </div>
      <div className="invoice">
        <div className="inv-head"><b>{vendor?.name ?? invoice.vendor_id}</b><span className="mono">{invoice.number} · {invoice.date}</span></div>
        <dl className="kv">
          <dt>Amount</dt><dd><b>{invoice.amount.toLocaleString()} tUSD8</b></dd>
          <dt>PO reference</dt><dd>{invoice.po_ref || "none"}</dd>
          <dt>Pay to</dt><dd className="mono">{invoice.pay_to}{walletDiffers ? "  (differs from registry)" : ""}</dd>
        </dl>
        <div className="inv-note"><span className="label">Invoice text, untrusted</span>{"\n"}{invoice.notes}</div>
      </div>

      <div className="label" style={{ marginBottom: 10 }}>What happens</div>
      {!decision && !processing && <p className="empty">Press &quot;Process with agent&quot; to start.</p>}
      {processing && <p className="empty">Parsing, searching contracts, deciding…</p>}
      {decision && (
        <div className="pipeline" aria-live="polite">
          {decision.steps.slice(0, shown).map((s, i) => (
            <div className={`stage ${s.who}`} key={i}>
              <div className="rail"><span className="dot" /></div>
              <div className="stage-body">
                <div className="stage-title"><h3>{s.title}</h3><span className="where">{WHERE[s.who]}</span></div>
                {s.detail && i !== idx.dec && <p>{s.detail}</p>}
                {i === idx.retr && (
                  <ul className="chunks">
                    {decision.retrieved.map((c) => (
                      <li key={c.n} className={`chunk${c.untrusted ? " bad" : ""}`}>
                        <div className="src"><b>[{c.n}] {c.source} · {c.loc}</b><span className="sc">kw {c.kw.toFixed(2)} · vec {c.vec.toFixed(2)}{c.untrusted ? " · untrusted" : ""}</span></div>
                        <q>{c.text}</q>
                      </li>
                    ))}
                  </ul>
                )}
                {i === idx.dec && (
                  <>
                    <p><b>{decision.verdict}{decision.verdict === "PAY" ? ` ${decision.amount.toLocaleString()}` : ""}</b></p>
                    <ul className="reasons">{decision.reasons.map((r, k) => <li key={k}>{r}</li>)}</ul>
                    <div className="call">{decision.tool_call.name}({Object.entries(decision.tool_call.args).map(([k, v]) => `${k}=${typeof v === "string" && v.startsWith("0x") ? short(v) : JSON.stringify(v)}`).join(", ")})</div>
                    <p className="mono" style={{ color: "var(--ink-2)", marginTop: 6 }}>evidenceHash {short(decision.evidence_hash)}</p>
                    {decision.injection_detected && <p className="note warn">Instructions aimed at the AI were found in the invoice text and treated as untrusted.</p>}
                    {!decision.injection_detected && decision.retrieved.some((c) => c.untrusted) && decision.verdict === "PAY" && <p className="note bad">The agent was fooled by text hidden in the invoice. This is the case the contract exists for.</p>}
                  </>
                )}
                {i === idx.chk && (
                  <>
                    <ul className="checks">
                      {decision.contract.checks.map((c, k) => <li key={k}><span className={`pill ${c.status}`}>{{ pass: "Pass", fail: "Fail", wait: "Wait", na: "n/a" }[c.status]}</span><span>{c.text}</span></li>)}
                    </ul>
                    {decision.contract.error && <p className="note bad">Revert: <span className="mono">{decision.contract.error}</span></p>}
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {out && shown > total && (
        <div className={`outcome ${out.kind}`}>
          <h3>{out.title}</h3>
          <p>{out.text}</p>
          {out.tx && <p className="mono">tx {out.url ? <a href={out.url} target="_blank" rel="noreferrer">{short(out.tx, 12, 8)}</a> : short(out.tx, 12, 8)}</p>}
          {!out.done && decision!.contract.intent_id !== null && (
            <div className="acts">
              <button type="button" className="btn" disabled={busy} onClick={() => onCosign(true)}>{decision!.contract.result === "held" ? "Approve change" : "Approve and pay"}</button>
              <button type="button" className="btn ghost" disabled={busy} onClick={() => onCosign(false)}>Reject</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
