"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { AppState, Invoice, Decision, FeedItem, CosignResult } from "@/lib/types";
import { api, ApiError } from "@/lib/api";
import ModeBanner from "./ModeBanner";
import InvoiceInbox from "./InvoiceInbox";
import AddInvoice from "./AddInvoice";
import DecisionView from "./DecisionView";
import OfficeView from "./OfficeView";
import MandatePanel from "./MandatePanel";
import TxFeed from "./TxFeed";
import ErrorBox from "./ErrorBox";

export default function Dashboard() {
  const [state, setState] = useState<AppState | null>(null);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [feed, setFeed] = useState<FeedItem[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [cosigns, setCosigns] = useState<Record<string, CosignResult>>({});
  const [processing, setProcessing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"decision" | "office">("decision");
  const [fatal, setFatal] = useState<ApiError | null>(null);
  const [toast, setToast] = useState("");
  const selRef = useRef<string | null>(null);
  selRef.current = selected;

  const refresh = useCallback(async () => {
    try {
      const [s, i, f] = await Promise.all([api.state(), api.invoices(), api.feed()]);
      setState(s); setInvoices(i); setFeed(f); setFatal(null);
      if (!selRef.current && i.length) setSelected(i[0].id);
    } catch (e) { setFatal(e as ApiError); }
  }, []);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 3000);
    return () => clearInterval(t);
  }, [refresh]);

  const fail = (e: unknown) => { setToast((e as Error).message); setTimeout(() => setToast(""), 6000); };

  async function process() {
    if (!selected) return;
    setProcessing(true); setToast("");
    try {
      const d = await api.process(selected);
      setDecisions((p) => ({ ...p, [selected]: d }));
      setCosigns((p) => { const n = { ...p }; delete n[selected]; return n; });
      await refresh();
    } catch (e) { fail(e); }
    setProcessing(false);
  }
  async function cosign(approve: boolean) {
    const d = selected ? decisions[selected] : null;
    if (!selected || !d || d.contract.intent_id === null) return;
    setBusy(true);
    try {
      const r = await api.cosign(d.contract.intent_id, approve);
      setCosigns((p) => ({ ...p, [selected]: r }));
      await refresh();
    } catch (e) { fail(e); }
    setBusy(false);
  }
  async function revoke() { setBusy(true); try { await api.revoke(); await refresh(); } catch (e) { fail(e); } setBusy(false); }
  async function reset() {
    setBusy(true);
    try { setState(await api.reset()); setDecisions({}); setCosigns({}); await refresh(); } catch (e) { fail(e); }
    setBusy(false);
  }
  async function naive(v: boolean) { setBusy(true); try { await api.setNaive(v); await refresh(); } catch (e) { fail(e); } setBusy(false); }

  if (fatal && !state) return <ErrorBox offline={fatal.offline} message={fatal.message} />;
  if (!state) return <p className="empty" role="status">Loading…</p>;

  const invoice = invoices.find((i) => i.id === selected) ?? null;
  const decision = selected ? decisions[selected] ?? null : null;
  const cs = selected ? cosigns[selected] ?? null : null;
  const paidCount = feed.filter((f) => f.status === "paid" && f.amount > 0).length;
  const officeOutcome = cs ? (cs.result === "paid" ? "paid" : cs.result === "cancelled" ? "cancelled" : cs.result === "reverted" ? "reverted" : "held") : null;

  return (
    <>
      <ModeBanner state={state} />
      {fatal && <ErrorBox offline={fatal.offline} message={fatal.message} />}
      {toast && <p className="toast" role="alert">{toast}</p>}
      <div className="grid">
        <div className="col">
          <InvoiceInbox invoices={invoices} vendors={state.vendors} selected={selected} onSelect={setSelected} />
          <AddInvoice vendors={state.vendors} onCreated={(i) => { setSelected(i.id); refresh(); }} />
        </div>
        <div className="col">
          <div role="tablist" aria-label="View" className="tabs">
            <button role="tab" id="t-dec" aria-selected={tab === "decision"} aria-controls="p-dec" className="tab" onClick={() => setTab("decision")}>Decision</button>
            <button role="tab" id="t-off" aria-selected={tab === "office"} aria-controls="p-off" className="tab" onClick={() => setTab("office")}>Office view</button>
          </div>
          {tab === "decision" ? (
            <div id="p-dec" role="tabpanel" aria-labelledby="t-dec">
              <DecisionView invoice={invoice} vendors={state.vendors} decision={decision} processing={processing} cosign={cs} busy={busy} onProcess={process} onCosign={cosign} />
            </div>
          ) : (
            <div id="p-off" role="tabpanel" aria-labelledby="t-off" className="col">
              <div className="stagebar" style={{ marginBottom: 0 }}>
                <span className="mono">{invoice ? `${invoice.number} · ${invoice.amount.toLocaleString()} tUSD8` : "No invoice selected"}</span>
                <button type="button" className="btn" onClick={process} disabled={!invoice || processing || busy}>{processing ? "Agent is working…" : "Process with agent"}</button>
              </div>
              <OfficeView invoice={invoice} decision={decision} outcomeKind={officeOutcome} revoked={state.mandate.revoked} paidCount={paidCount} />
            </div>
          )}
        </div>
        <div className="col">
          <MandatePanel state={state} busy={busy} onRevoke={revoke} onReset={reset} onNaive={naive} />
          <TxFeed items={feed} />
        </div>
      </div>
    </>
  );
}
