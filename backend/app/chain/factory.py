from __future__ import annotations

from ..config import Settings
from .base import Chain
from .sim import SimChain


def make_chain(settings: Settings) -> Chain:
    if settings.mode == "chain":
        from .web3_chain import Web3Chain

        return Web3Chain(settings)
    return SimChain()
