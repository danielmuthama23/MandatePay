"""Copy ABIs from the Foundry build output into the backend (run after `forge build`).

    python scripts/export_abis.py
"""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = root / "contracts" / "out"
dest = Path(__file__).resolve().parents[1] / "app" / "chain" / "abis"
dest.mkdir(parents=True, exist_ok=True)
for name in ["MandateVault", "VendorRegistry", "IntentRegistry", "DisputeEscrow", "AgentIdentity", "MockTUSD8"]:
    data = json.loads((out / f"{name}.sol" / f"{name}.json").read_text())
    (dest / f"{name}.json").write_text(json.dumps(data["abi"], indent=1))
    print("exported", name, len(data["abi"]), "entries")
