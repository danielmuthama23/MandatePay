import type {
  AppState, Invoice, NewInvoice, Decision, CosignResult, FeedItem, Chunk,
} from "./types";

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  offline: boolean;
  constructor(message: string, offline = false) {
    super(message);
    this.offline = offline;
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
      cache: "no-store",
    });
  } catch {
    throw new ApiError("Cannot reach the MandatePay backend.", true);
  }
  if (!res.ok) {
    let detail = "";
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      detail = res.statusText;
    }
    throw new ApiError(`The backend answered ${res.status}: ${detail}`);
  }
  return (await res.json()) as T;
}

const post = <T,>(p: string, body?: unknown) =>
  req<T>(p, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  state: () => req<AppState>("/api/state"),
  invoices: () => req<Invoice[]>("/api/invoices"),
  createInvoice: (b: NewInvoice) => post<Invoice>("/api/invoices", b),
  process: (id: string) => post<Decision>(`/api/invoices/${encodeURIComponent(id)}/process`),
  cosign: (intentId: number, approve: boolean) => post<CosignResult>(`/api/intents/${intentId}/cosign`, { approve }),
  revoke: () => post<{ revoked: boolean; tx_hash: string | null; explorer_url: string | null }>("/api/mandate/revoke"),
  reset: () => post<AppState>("/api/mandate/reset"),
  setNaive: (naive: boolean) => post<{ naive: boolean }>("/api/agent/naive", { naive }),
  feed: () => req<FeedItem[]>("/api/feed"),
  knowledge: () => req<Chunk[]>("/api/knowledge"),
  search: (q: string) => req<Chunk[]>(`/api/knowledge/search?q=${encodeURIComponent(q)}`),
};

export const short = (h?: string | null, a = 10, b = 6) =>
  !h ? "" : h.length <= a + b + 1 ? h : `${h.slice(0, a)}…${h.slice(-b)}`;
