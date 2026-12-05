// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title AgentIdentity
/// @notice A small identity record for the payments agent, modelled on the idea behind ERC-8004
/// ("trustless agents"): an agent gets an on-chain id, a signing key, and a metadata URI that
/// describes what it is and what it may do.
/// This is NOT the canonical ERC-8004 registry. If the Aevum testnet ships the official registry,
/// replace this contract with it (the vault only needs the agent key, not this record).
contract AgentIdentity {
    error NotAgentOwner();
    error UnknownAgent();

    struct Agent {
        address owner;
        address key;
        string name;
        string metadataURI;
        bool active;
        uint64 registeredAt;
    }

    Agent[] private _agents;

    event AgentRegistered(uint256 indexed id, address indexed owner, address indexed key, string name, string metadataURI);
    event AgentKeyRotated(uint256 indexed id, address newKey);
    event AgentActiveSet(uint256 indexed id, bool active);

    function register(address key, string calldata name, string calldata metadataURI) external returns (uint256 id) {
        id = _agents.length;
        _agents.push(Agent(msg.sender, key, name, metadataURI, true, uint64(block.timestamp)));
        emit AgentRegistered(id, msg.sender, key, name, metadataURI);
    }

    function rotateKey(uint256 id, address newKey) external {
        Agent storage a = _get(id);
        if (msg.sender != a.owner) revert NotAgentOwner();
        a.key = newKey;
        emit AgentKeyRotated(id, newKey);
    }

    function setActive(uint256 id, bool active) external {
        Agent storage a = _get(id);
        if (msg.sender != a.owner) revert NotAgentOwner();
        a.active = active;
        emit AgentActiveSet(id, active);
    }

    function get(uint256 id) external view returns (Agent memory) {
        return _get(id);
    }

    function count() external view returns (uint256) {
        return _agents.length;
    }

    function _get(uint256 id) private view returns (Agent storage) {
        if (id >= _agents.length) revert UnknownAgent();
        return _agents[id];
    }
}
