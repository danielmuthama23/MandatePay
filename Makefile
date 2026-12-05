# Convenience targets. Foundry (forge, anvil), Python 3.11+ and Node 20+ are required.
SHELL := /bin/bash
ANVIL_OWNER_KEY := 0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80
ANVIL_AGENT_KEY := 0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d
ANVIL_AGENT_ADDR := 0x70997970C51812dc3A010C7d01b50e0d17dc79C8

setup:            ## install everything
	cd backend && pip install -r requirements.txt
	cd frontend && npm install
	cd contracts && ([ -d lib/forge-std ] || forge install foundry-rs/forge-std --no-git)

test: test-contracts test-backend   ## all tests

test-contracts:
	cd contracts && forge test -vv

test-backend:
	cd backend && python -m pytest -q

backend:          ## API on :8000 (simulation mode unless MANDATEPAY_MODE=chain)
	cd backend && uvicorn app.main:app --port 8000 --reload

frontend:         ## UI on :3000
	cd frontend && npm run dev

mcp:              ## MCP server (stdio). Set MANDATEPAY_API_URL=http://localhost:8000 to share state with the UI
	cd backend && python -m app.mcp_server

anvil:            ## local EVM node
	anvil --port 8545

deploy-local:     ## deploy all contracts to the local anvil node
	cd contracts && DEPLOYER_PRIVATE_KEY=$(ANVIL_OWNER_KEY) AGENT_ADDRESS=$(ANVIL_AGENT_ADDR) \
	  forge script script/Deploy.s.sol --rpc-url http://127.0.0.1:8545 --broadcast

e2e-local:        ## full scenario run against anvil with real transactions
	cd backend && MANDATEPAY_MODE=chain AGENT_PRIVATE_KEY=$(ANVIL_AGENT_KEY) OWNER_PRIVATE_KEY=$(ANVIL_OWNER_KEY) python scripts/e2e_chain.py

abis:             ## refresh backend ABIs after changing contracts
	cd contracts && forge build && cd ../backend && python scripts/export_abis.py

.PHONY: setup test test-contracts test-backend backend frontend mcp anvil deploy-local e2e-local abis
