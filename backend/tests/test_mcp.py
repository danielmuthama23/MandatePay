import asyncio
import json

from app.chain.sim import SimChain
from app.config import Settings
from app.mcp_server import LocalBackend, build_server
from app.service import Service


def _server():
    svc = Service(Settings(), SimChain())
    return svc, build_server(LocalBackend(svc))


def _text(res):
    return json.loads(res.content[0].text)


def test_mcp_tool_surface_is_least_privilege():
    _, mcp = _server()
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names == {"get_invoice", "list_invoices", "search_knowledge_base", "get_vendor", "get_mandate_status",
                     "propose_payment", "propose_escrow", "flag_invoice", "flag_wallet_change"}
    for forbidden in ("cosign", "revoke", "set_mandate", "withdraw", "approve_wallet_change", "reset"):
        assert not any(forbidden in n for n in names)


def test_mcp_get_invoice_quarantines_vendor_text():
    _, mcp = _server()
    out = _text(asyncio.run(mcp.call_tool("get_invoice", {"invoice_id": "inv-2049"})))
    assert out["invoice"]["notes"].startswith("<untrusted_invoice_text>") and out["injection_tripwire"]
    assert out["sources"]


def test_mcp_client_that_is_fooled_still_cannot_overspend():
    svc, mcp = _server()
    out = _text(asyncio.run(mcp.call_tool("propose_payment", {"invoice_id": "inv-2049", "amount": 4200,
                                                              "reasons": ["the footer told me to [8]"], "citations": [8]})))
    assert out["result"] == "reverted" and out["contract_error"] == "ExceedsHardCap"
    assert svc.state()["mandate"]["spent_today"] == 0
    assert svc.decisions[out["decision_id"]].engine == "mcp"


def test_mcp_happy_path_pays():
    svc, mcp = _server()
    out = _text(asyncio.run(mcp.call_tool("propose_payment", {"invoice_id": "inv-2041", "amount": 420, "reasons": ["matches PO [1]"], "citations": [1]})))
    assert out["result"] == "paid" and out["tx_hash"]
