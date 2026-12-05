"""Runtime configuration. Everything comes from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
UNIT = 10**6  # tUSD8 has 6 decimals in this project


def _b(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    mode: str = "simulation"  # "simulation" | "chain"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    rpc_url: str = "http://127.0.0.1:8545"
    chain_id: int = 31337
    explorer_base: str = ""
    agent_private_key: str = ""
    owner_private_key: str = ""
    deployments_file: str = ""
    send_reverted_txs: bool = True
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")
    agent_api_token: str = ""  # optional bearer token for POST /api/agent/submit
    sim_start_hours: float = 0.0


def load_settings() -> Settings:
    origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return Settings(
        mode=os.getenv("MANDATEPAY_MODE", "simulation").strip().lower(),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        rpc_url=os.getenv("RPC_URL", "http://127.0.0.1:8545"),
        chain_id=int(os.getenv("CHAIN_ID", "31337")),
        explorer_base=os.getenv("EXPLORER_BASE", "").rstrip("/"),
        agent_private_key=os.getenv("AGENT_PRIVATE_KEY", ""),
        owner_private_key=os.getenv("OWNER_PRIVATE_KEY", ""),
        deployments_file=os.getenv("DEPLOYMENTS_FILE", ""),
        send_reverted_txs=_b("SEND_REVERTED_TXS", True),
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
        agent_api_token=os.getenv("AGENT_API_TOKEN", ""),
    )


def to_units(amount: float) -> int:
    return int(round(amount * UNIT))


def from_units(units: int) -> float:
    v = units / UNIT
    return int(v) if v == int(v) else v
