export type InvoiceStatus = "new" | "paid" | "pending" | "held" | "flagged" | "reverted";
export type CheckStatus = "pass" | "fail" | "wait" | "na";
export type ContractResult = "paid" | "pending" | "reverted" | "flagged" | "held";

export interface Vendor {
  id: string;
  name: string;
  wallet: string;
  monthly_cap: number;
  spent_month: number;
  pending_wallet_change: string | null;
}

export interface AppState {
  mode: "simulation" | "chain";
  agent: { id: string; name: string; engine: string; naive: boolean };
  chain: { chain_id: number; explorer_base: string; addresses: Record<string, string> };
  mandate: {
    auto_limit: number;
    hard_cap: number;
    daily_cap: number;
    spent_today: number;
    expires_at: string;
    revoked: boolean;
  };
  vendors: Vendor[];
}

export interface Invoice {
  id: string;
  vendor_id: string;
  number: string;
  amount: number;
  po_ref: string;
  date: string;
  pay_to: string;
  notes: string;
  status: InvoiceStatus;
  scenario?: string;
  decision_id?: string | null;
}

export interface NewInvoice {
  vendor_id: string;
  number: string;
  amount: number;
  po_ref: string;
  pay_to: string;
  notes: string;
  date?: string;
}

export interface Retrieved {
  n: number;
  source: string;
  loc: string;
  text: string;
  kw: number;
  vec: number;
  score: number;
  untrusted: boolean;
}

export interface Step {
  who: "agent" | "chain" | "human";
  title: string;
  detail?: string;
}

export interface Check {
  status: CheckStatus;
  text: string;
}

export interface Decision {
  id: string;
  invoice_id: string;
  verdict: "PAY" | "FLAG";
  amount: number;
  reasons: string[];
  citations: number[];
  injection_detected: boolean;
  evidence_hash: string;
  tool_call: { name: string; args: Record<string, unknown> };
  retrieved: Retrieved[];
  steps: Step[];
  contract: {
    result: ContractResult;
    error: string | null;
    tx_hash: string | null;
    explorer_url: string | null;
    intent_id: number | null;
    checks: Check[];
  };
}

export interface CosignResult {
  result: "paid" | "reverted" | "cancelled" | "held";
  tx_hash: string | null;
  explorer_url: string | null;
  message: string;
}

export interface FeedItem {
  id: number;
  label: string;
  amount: number;
  status: string;
  tx_hash: string | null;
  explorer_url: string | null;
  ts: string;
}

export interface Chunk {
  id: string;
  source: string;
  loc: string;
  text: string;
  kw?: number;
  vec?: number;
  score?: number;
}
