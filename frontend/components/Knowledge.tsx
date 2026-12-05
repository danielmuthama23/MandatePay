"use client";
import { useCallback, useEffect, useState } from "react";
import type { Chunk } from "@/lib/types";
import { api, ApiError } from "@/lib/api";
import ErrorBox from "./ErrorBox";

export default function Knowledge() {
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [q, setQ] = useState("");
  const [searched, setSearched] = useState(false);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setChunks(await api.knowledge()); setErr(null); } catch (e) { setErr(e as ApiError); }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (!q.trim()) { setSearched(false); load(); return; }
    setBusy(true);
    try { setChunks(await api.search(q.trim())); setSearched(true); setErr(null); } catch (x) { setErr(x as ApiError); }
    setBusy(false);
  }

  return (
    <section className="panel">
      <h2 style={{ fontSize: 20, marginBottom: 4 }}>Knowledge base</h2>
      <p className="fine" style={{ marginTop: 0 }}>Contracts, purchase orders and the payment policy, split by clause. The agent searches these with keyword and vector search and must cite what it uses.</p>
      <form className="search" onSubmit={search} role="search">
        <label htmlFor="kb-q" className="label" style={{ width: "100%" }}>Search clauses</label>
        <input id="kb-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder="net-30, wallet change, duplicate invoice" />
        <button className="btn" disabled={busy}>{busy ? "Searching…" : "Search"}</button>
      </form>
      {err && <ErrorBox offline={err.offline} message={err.message} />}
      {!err && chunks.length === 0 && <p className="empty">{searched ? "No passages matched." : "No documents indexed yet."}</p>}
      <ul className="kb">
        {chunks.map((c) => (
          <li key={c.id}>
            <div className="src"><b>{c.source} · {c.loc}</b>{c.score !== undefined && <span className="mono">score {c.score.toFixed(2)}{c.kw !== undefined ? ` · kw ${c.kw.toFixed(2)}` : ""}{c.vec !== undefined ? ` · vec ${c.vec.toFixed(2)}` : ""}</span>}</div>
            <p>{c.text}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
