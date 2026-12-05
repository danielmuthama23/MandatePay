"use client";
import { useState } from "react";
import type { AppState } from "@/lib/types";
import { short } from "@/lib/api";

function CopyAddr({ name, value }: { name: string; value: string }) {
  const [done, setDone] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setDone(true);
      setTimeout(() => setDone(false), 1400);
    } catch {
      const el = document.getElementById(`addr-${name}`);
      if (el) { const r = document.createRange(); r.selectNodeContents(el); const s = window.getSelection(); s?.removeAllRanges(); s?.addRange(r); }
    }
  }
  return (
    <span className="addr">
      <span className="label">{name}</span>
      <span className="mono" id={`addr-${name}`} title={value}>{short(value, 8, 6)}</span>
      <button type="button" onClick={copy} aria-label={`Copy ${name} address`}>{done ? "Copied" : "Copy"}</button>
    </span>
  );
}

export default function ModeBanner({ state }: { state: AppState }) {
  const chain = state.mode === "chain";
  return (
    <section className={`banner ${chain ? "chain" : "sim"}`} aria-label="Mode">
      <b>{chain ? "On-chain mode" : "Simulation mode"}</b>
      <span>
        {chain
          ? `Transactions go to chain ${state.chain.chain_id}. Hashes link to the explorer.`
          : "No blockchain calls. The contract rules run locally and hashes are placeholders."}
      </span>
      <span className="mono">Agent: {state.agent.name} · engine {state.agent.engine}{state.agent.naive ? " · fooled" : ""}</span>
      <details className="addr-details">
        <summary>Contract addresses</summary>
        <div className="addrs" style={{ marginTop: 8 }}>
          {Object.entries(state.chain.addresses).map(([k, v]) => <CopyAddr key={k} name={k} value={v} />)}
        </div>
      </details>
    </section>
  );
}
