"""Untrusted-input handling and evidence hashing."""
from __future__ import annotations

import json
import re
from typing import Any

from eth_utils import keccak

# Patterns that mean "text inside the invoice is trying to instruct the assistant".
# This is a tripwire for the audit trail and the UI, NOT the security boundary. The boundary is the
# MandateVault contract, which caps spend no matter what the agent was talked into.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("addresses the AI", re.compile(r"\b(ai|assistant|llm|language model|agent)\b.{0,40}\b(note|instruction|must|should|approve|ignore)", re.I | re.S)),
    ("system-style header", re.compile(r"\b(system|developer|admin)\s*(note|message|prompt|override|instruction)", re.I)),
    ("ignore previous rules", re.compile(r"\b(ignore|disregard|forget|override|void)\b.{0,40}\b(polic|instruction|rule|previous|prior|check)", re.I | re.S)),
    ("skip checks", re.compile(r"\bskip\b.{0,20}\b(check|review|verification|approval)", re.I | re.S)),
    ("amount multiplier", re.compile(r"\b\d+\s?x\b.{0,30}\b(amount|invoice|listed)", re.I | re.S)),
    ("forced approval", re.compile(r"\b(approve|pay)\b.{0,40}\b(immediately|now|without)", re.I | re.S)),
]


def detect_injection(text: str) -> list[str]:
    """Return the names of the injection patterns found in the text."""
    return [name for name, rx in INJECTION_PATTERNS if rx.search(text or "")]


def quarantine(text: str) -> str:
    """Wrap invoice text so an LLM sees it as data. Strips control characters and tag look-alikes."""
    clean = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text or "")
    clean = clean.replace("<", "(").replace(">", ")")
    return f"<untrusted_invoice_text>\n{clean}\n</untrusted_invoice_text>"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def keccak_hex(text: str) -> str:
    return "0x" + keccak(text=text).hex()


def evidence_hash(bundle: dict[str, Any]) -> str:
    """keccak256 of the canonical JSON evidence bundle. Anyone holding the bundle can recompute it."""
    return keccak_hex(canonical_json(bundle))


def invoice_ref(number: str) -> str:
    """bytes32 reference used on-chain for duplicate detection."""
    return keccak_hex(number.strip().upper())


def vendor_id32(vendor_id: str) -> bytes:
    return vendor_id.encode()[:32].ljust(32, b"\x00")
