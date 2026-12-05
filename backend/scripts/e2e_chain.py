"""End-to-end check against a real EVM node (anvil or the Aevum testnet).

Prereqs: contracts deployed, env vars set (MANDATEPAY_MODE=chain, AGENT_PRIVATE_KEY, OWNER_PRIVATE_KEY, RPC_URL).
    python scripts/e2e_chain.py
Prints every scenario with its real transaction hash. Exit code 1 if any expectation fails.
"""
import os
import sys

from fastapi.testclient import TestClient

from app.api import create_app
from app.config import load_settings

os.environ.setdefault("MANDATEPAY_MODE", "chain")
c = TestClient(create_app(load_settings()))
ok = True


def run(inv, want_result, want_error=None, naive=False):
    global ok
    c.post("/api/agent/naive", json={"naive": naive})
    d = c.post(f"/api/invoices/{inv}/process").json()
    k = d["contract"]
    good = k["result"] == want_result and (want_error is None or k["error"] == want_error)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  {inv:10} {d['tool_call']['name']:18} -> {k['result']:9} {k['error'] or '':18} tx={k['tx_hash']}")
    return d


run("inv-2038", "paid")
run("inv-2041", "paid")
run("inv-2038r", "flagged")
run("inv-2049", "reverted", "ExceedsHardCap", naive=True)
d = run("inv-2052", "pending")
r = c.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()
ok &= r["result"] == "paid"; print("PASS" if r["result"] == "paid" else "FAIL", " cosign ->", r["result"], r["tx_hash"])
d = run("inv-7710", "held")
r = c.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()
ok &= r["error"] == "CooldownActive"; print("PASS" if r["error"] == "CooldownActive" else "FAIL", " early wallet approval ->", r["error"])
c.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": False})
run("inv-3002", "held")
print("revoke ->", c.post("/api/mandate/revoke").json()["tx_hash"])
run("inv-2055", "reverted", "SessionKeyRevoked")
ev = c.get("/api/decisions/dec-1/evidence").json()
ok &= ev["evidence_hash"] == ev["recorded_hash"]
print("PASS" if ev["evidence_hash"] == ev["recorded_hash"] else "FAIL", " evidence hash recomputes")
sys.exit(0 if ok else 1)
