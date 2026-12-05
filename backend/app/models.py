"""Pydantic models shared by the API, the pipeline and the MCP server."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

InvoiceStatus = Literal["new", "paid", "pending", "held", "flagged", "reverted"]
ContractResultName = Literal["paid", "pending", "reverted", "flagged", "held"]
CheckStatus = Literal["pass", "fail", "wait", "na"]


class Invoice(BaseModel):
    id: str
    vendor_id: str
    number: str
    amount: float
    po_ref: str
    date: str = ""
    pay_to: str
    notes: str = ""
    status: InvoiceStatus = "new"
    scenario: Optional[str] = None
    decision_id: Optional[str] = None


class NewInvoice(BaseModel):
    vendor_id: str
    number: str
    amount: float = Field(gt=0)
    po_ref: str
    pay_to: str
    notes: str = ""
    date: Optional[str] = None


class Retrieved(BaseModel):
    n: int
    source: str
    loc: str
    text: str
    kw: float
    vec: float
    score: float
    untrusted: bool = False


class Step(BaseModel):
    who: Literal["agent", "chain", "human"]
    title: str
    detail: str = ""


class Check(BaseModel):
    status: CheckStatus
    text: str


class ToolCall(BaseModel):
    name: str
    args: dict[str, Any]


class ContractOutcome(BaseModel):
    result: ContractResultName
    error: Optional[str] = None
    tx_hash: Optional[str] = None
    explorer_url: Optional[str] = None
    intent_id: Optional[int] = None
    message: str = ""
    checks: list[Check] = []


class Decision(BaseModel):
    id: str
    invoice_id: str
    engine: str = "rules"
    verdict: Literal["PAY", "FLAG"]
    amount: float = 0
    reasons: list[str] = []
    citations: list[int] = []
    injection_detected: bool = False
    injection_patterns: list[str] = []
    evidence_hash: str
    tool_call: ToolCall
    retrieved: list[Retrieved] = []
    steps: list[Step] = []
    contract: ContractOutcome


class AgentAction(BaseModel):
    """What an agent (rules, LLM or an external MCP client) asks the system to do.

    This is the ONLY surface an agent has. Note there is no cosign, revoke or limit-setting action.
    """

    action: Literal["propose_payment", "propose_escrow", "flag", "flag_wallet_change"]
    vendor_id: str
    amount: float = 0
    reason: str = ""
    new_wallet: Optional[str] = None
    reasons: list[str] = []
    citations: list[int] = []
    injection_detected: bool = False
    injection_patterns: list[str] = []
    engine: str = "rules"
