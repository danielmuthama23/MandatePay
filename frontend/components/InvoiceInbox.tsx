"use client";
import type { Invoice, Vendor } from "@/lib/types";

export default function InvoiceInbox({
  invoices, vendors, selected, onSelect,
}: { invoices: Invoice[]; vendors: Vendor[]; selected: string | null; onSelect: (id: string) => void }) {
  const vname = (id: string) => vendors.find((v) => v.id === id)?.name.split(",")[0] ?? id;
  return (
    <div className="panel">
      <span className="label">Invoice inbox</span>
      {invoices.length === 0 && <p className="empty">No invoices yet. Add one below.</p>}
      <ul className="inbox">
        {invoices.map((inv) => (
          <li key={inv.id}>
            <button type="button" className="inv" aria-pressed={selected === inv.id} onClick={() => onSelect(inv.id)}>
              <b>{inv.number}</b>
              <span className={`pill ${inv.status}`}>{inv.status}</span>
              <small>{vname(inv.vendor_id)} · {inv.amount.toLocaleString()} tUSD8{inv.scenario ? ` · ${inv.scenario}` : ""}</small>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
