"use client";
import type { FeedItem } from "@/lib/types";
import { short } from "@/lib/api";

export default function TxFeed({ items }: { items: FeedItem[] }) {
  return (
    <div className="panel">
      <span className="label">Live transaction feed</span>
      {items.length === 0 && <p className="empty">Nothing yet. Process an invoice to see transactions.</p>}
      <ul className="feed">
        {items.map((f) => (
          <li key={f.id}>
            <span>{f.label}</span>
            <span><span className={`pill ${f.status}`}>{f.status}</span></span>
            <span className="h">
              {f.amount ? `${f.amount.toLocaleString()} tUSD8 · ` : ""}
              {f.tx_hash ? (f.explorer_url ? <a href={f.explorer_url} target="_blank" rel="noreferrer">{short(f.tx_hash)}</a> : short(f.tx_hash)) : "no transaction"}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
