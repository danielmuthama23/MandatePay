"""FastAPI app. Routes follow docs/API.md."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .chain.factory import make_chain
from .config import Settings, load_settings
from .models import AgentAction, Decision, Invoice, NewInvoice
from .service import Service


class CosignBody(BaseModel):
    approve: bool


class NaiveBody(BaseModel):
    naive: bool


class AdvanceBody(BaseModel):
    hours: float = 48


class SubmitBody(BaseModel):
    invoice_id: str
    action: AgentAction


def create_app(settings: Optional[Settings] = None, service: Optional[Service] = None) -> FastAPI:
    settings = settings or load_settings()
    svc = service or Service(settings, make_chain(settings))
    app = FastAPI(title="MandatePay API", version="1.0.0",
                  description="AI accounts-payable agent whose spending is enforced by a smart contract.")
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"], allow_headers=["*"])
    app.state.service = svc

    def _inv(invoice_id: str) -> Invoice:
        try:
            return svc.get_invoice(invoice_id)
        except KeyError:
            raise HTTPException(404, f"Invoice '{invoice_id}' was not found.")

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return svc.state()

    @app.get("/api/invoices", response_model=list[Invoice])
    def invoices() -> list[Invoice]:
        return svc.list_invoices()

    @app.post("/api/invoices", response_model=Invoice)
    def add_invoice(body: NewInvoice) -> Invoice:
        return svc.add_invoice(body)

    @app.post("/api/invoices/{invoice_id}/process", response_model=Decision)
    def process(invoice_id: str) -> Decision:
        _inv(invoice_id)
        return svc.process(invoice_id)

    @app.get("/api/invoices/{invoice_id}/context")
    def context(invoice_id: str) -> dict[str, Any]:
        """Parsed invoice + numbered sources, for external agents (MCP) that decide on their own."""
        _inv(invoice_id)
        return svc.context(invoice_id)

    @app.get("/api/decisions/{decision_id}")
    def decision(decision_id: str) -> Decision:
        if decision_id not in svc.decisions:
            raise HTTPException(404, "Decision not found.")
        return svc.decisions[decision_id]

    @app.get("/api/decisions/{decision_id}/evidence")
    def evidence(decision_id: str) -> dict[str, Any]:
        """The evidence bundle and a freshly computed hash. It must equal the hash stored on-chain."""
        try:
            return svc.evidence(decision_id)
        except KeyError:
            raise HTTPException(404, "Decision not found.")

    @app.post("/api/intents/{intent_id}/cosign")
    def cosign(intent_id: int, body: CosignBody) -> dict[str, Any]:
        return svc.cosign(intent_id, body.approve)

    @app.post("/api/mandate/revoke")
    def revoke() -> dict[str, Any]:
        return svc.revoke()

    @app.post("/api/mandate/reset")
    def reset() -> dict[str, Any]:
        if svc.chain.mode != "simulation":
            raise HTTPException(400, "Reset is only available in simulation mode. Redeploy the contracts to start over.")
        return svc.reset()

    @app.post("/api/agent/naive")
    def naive(body: NaiveBody) -> dict[str, bool]:
        return {"naive": svc.set_naive(body.naive)}

    @app.post("/api/sim/advance-time")
    def advance(body: AdvanceBody) -> dict[str, Any]:
        if svc.chain.mode != "simulation":
            raise HTTPException(400, "Time travel is only available in simulation mode.")
        svc.chain.advance_time(body.hours)  # type: ignore[attr-defined]
        return svc.state()

    def agent_auth(authorization: Optional[str] = Header(default=None)) -> None:
        if settings.agent_api_token and authorization != f"Bearer {settings.agent_api_token}":
            raise HTTPException(401, "Missing or wrong agent token.")

    @app.post("/api/agent/submit", response_model=Decision)
    def submit(body: SubmitBody, _: None = Depends(agent_auth)) -> Decision:
        """Agent-scope entry point for external agents (the MCP server uses it). It can only propose or flag."""
        _inv(body.invoice_id)
        return svc.submit(body.invoice_id, body.action)

    @app.get("/api/feed")
    def feed() -> list[dict[str, Any]]:
        return svc.feed()

    @app.get("/api/knowledge")
    def knowledge() -> list[dict[str, str]]:
        return svc.knowledge()

    @app.get("/api/knowledge/search")
    def search(q: str, k: int = 5) -> list[dict[str, Any]]:
        return svc.search(q, k)

    return app
