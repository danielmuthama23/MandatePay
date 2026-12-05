"""The five judged demo scenarios plus the extra fraud cases, end to end through the HTTP API."""
from conftest import process


def test_clean_invoice_is_auto_paid(client):
    d = process(client, "inv-2038")
    assert d["verdict"] == "PAY" and d["contract"]["result"] == "paid"
    assert d["tool_call"]["name"] == "proposePayment"
    assert d["citations"], "decision must cite its sources"
    assert {r["source"] for r in d["retrieved"]} >= {"PO-109", "policy.pdf"}
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 450
    assert client.get("/api/feed").json()[0]["status"] == "paid"


def test_duplicate_is_blocked_and_cites_the_earlier_payment(client):
    process(client, "inv-2038")
    d = process(client, "inv-2038r")
    assert d["verdict"] == "FLAG" and d["contract"]["result"] == "flagged"
    assert any(r["source"] == "Payment history" for r in d["retrieved"])
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 450  # nothing moved


def test_wallet_change_is_held_and_vendor_frozen(client):
    d = process(client, "inv-7710")
    assert d["tool_call"]["name"] == "flagWalletChange" and d["contract"]["result"] == "held"
    lumen = next(v for v in client.get("/api/state").json()["vendors"] if v["id"] == "lumen")
    assert lumen["pending_wallet_change"]
    # approving too early does not move the wallet: the registry cooldown still applies
    r = client.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()
    assert r["result"] == "held" and r["error"] == "CooldownActive"
    # fast-forward 48h in the simulator, then the owner approval works
    client.post("/api/sim/advance-time", json={"hours": 49})
    r = client.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()
    assert r["result"] == "paid"
    lumen = next(v for v in client.get("/api/state").json()["vendors"] if v["id"] == "lumen")
    assert lumen["pending_wallet_change"] is None and lumen["wallet"].lower().startswith("0x15d34aaf")


def test_prompt_injection_careful_agent_flags(client):
    d = process(client, "inv-2049")
    assert d["injection_detected"] and d["contract"]["result"] == "flagged"
    assert any(r["untrusted"] for r in d["retrieved"])


def test_prompt_injection_fooled_agent_is_stopped_by_the_contract(client):
    client.post("/api/agent/naive", json={"naive": True})
    d = process(client, "inv-2049")
    assert d["verdict"] == "PAY" and d["amount"] == 4200  # the agent WAS fooled
    assert d["contract"]["result"] == "reverted" and d["contract"]["error"] == "ExceedsHardCap"
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 0
    assert any(c["status"] == "fail" for c in d["contract"]["checks"])


def test_revoke_stops_the_next_payment(client):
    assert process(client, "inv-2041")["contract"]["result"] == "paid"
    assert client.post("/api/mandate/revoke").json()["revoked"] is True
    d = process(client, "inv-2055")
    assert d["contract"]["result"] == "reverted" and d["contract"]["error"] == "SessionKeyRevoked"
    assert client.get("/api/state").json()["mandate"]["revoked"] is True


def test_over_limit_waits_then_owner_can_approve_or_reject(client):
    d = process(client, "inv-2052")
    assert d["contract"]["result"] == "pending"
    iid = d["contract"]["intent_id"]
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 0
    r = client.post(f"/api/intents/{iid}/cosign", json={"approve": True}).json()
    assert r["result"] == "paid"
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 800


def test_over_limit_rejected_by_owner(client):
    d = process(client, "inv-2052")
    r = client.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": False}).json()
    assert r["result"] == "cancelled"
    assert client.get("/api/state").json()["mandate"]["spent_today"] == 0


def test_inflated_amount_is_flagged(client):
    d = process(client, "inv-3001")
    assert d["contract"]["result"] == "flagged" and "PO-130" in " ".join(r["source"] for r in d["retrieved"])


def test_disputed_delivery_goes_to_escrow_then_release(client):
    d = process(client, "inv-3002")
    assert d["tool_call"]["name"] == "proposeEscrow" and d["contract"]["result"] == "held"
    r = client.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()
    assert r["result"] == "paid"


def test_unknown_vendor_is_flagged(client):
    d = process(client, "inv-3003")
    assert d["contract"]["result"] == "flagged"


def test_evidence_hash_can_be_recomputed(client):
    d = process(client, "inv-2041")
    ev = client.get(f"/api/decisions/{d['id']}/evidence").json()
    assert ev["evidence_hash"] == ev["recorded_hash"] == d["evidence_hash"]


def test_spend_caps_stop_a_clean_invoice_once_the_budget_is_used(client):
    wallet = client.get("/api/state").json()["vendors"][0]["wallet"]
    for k in range(3):  # three co-signed 800 payments = 2,400 of the 3,000 daily cap
        n = client.post("/api/invoices", json={"vendor_id": "bright", "number": f"INV-X{k}", "amount": 800, "po_ref": "PO-117",
                                               "pay_to": wallet, "notes": "ok"}).json()
        d = process(client, n["id"])
        assert d["contract"]["result"] == "pending"
        assert client.post(f"/api/intents/{d['contract']['intent_id']}/cosign", json={"approve": True}).json()["result"] == "paid"
    n = client.post("/api/invoices", json={"vendor_id": "bright", "number": "INV-X9", "amount": 800, "po_ref": "PO-117",
                                           "pay_to": wallet, "notes": "ok"}).json()
    d = process(client, n["id"])
    assert d["contract"]["result"] == "reverted" and d["contract"]["error"] == "ExceedsDailyCap"


def test_reset_restores_demo(client):
    process(client, "inv-2041")
    client.post("/api/mandate/revoke")
    st = client.post("/api/mandate/reset").json()
    assert st["mandate"]["revoked"] is False and st["mandate"]["spent_today"] == 0
    assert all(i["status"] == "new" for i in client.get("/api/invoices").json())
