// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IIntentRegistry} from "./interfaces/IMandate.sol";

/// @title IntentRegistry
/// @notice Append-only audit log. Every action the agent takes through the vault is stored here together
/// with the hash of the evidence bundle (invoice, retrieved clauses, reasoning) the agent used.
/// Anyone can later recompute the hash from the off-chain bundle and compare.
contract IntentRegistry is IIntentRegistry {
    error NotVault();
    error VaultAlreadySet();
    error NotDeployer();
    error UnknownIntent();

    struct Intent {
        Kind kind;
        Status status;
        bytes32 vendorId;
        uint256 amount;
        bytes32 invoiceRef;
        bytes32 evidenceHash;
        address proposer;
        uint64 createdAt;
    }

    address public immutable deployer;
    address public vault;
    Intent[] private _intents;

    event IntentRecorded(
        uint256 indexed id,
        Kind kind,
        Status status,
        bytes32 indexed vendorId,
        uint256 amount,
        bytes32 invoiceRef,
        bytes32 evidenceHash,
        address proposer
    );
    event IntentStatusChanged(uint256 indexed id, Status status);

    constructor() {
        deployer = msg.sender;
    }

    /// @notice One-time wiring. After this only the vault can write.
    function setVault(address vault_) external {
        if (msg.sender != deployer) revert NotDeployer();
        if (vault != address(0)) revert VaultAlreadySet();
        vault = vault_;
    }

    function record(
        Kind kind,
        Status status,
        bytes32 vendorId,
        uint256 amount,
        bytes32 invoiceRef,
        bytes32 evidenceHash,
        address proposer
    ) external returns (uint256 id) {
        if (msg.sender != vault) revert NotVault();
        id = _intents.length;
        _intents.push(Intent(kind, status, vendorId, amount, invoiceRef, evidenceHash, proposer, uint64(block.timestamp)));
        emit IntentRecorded(id, kind, status, vendorId, amount, invoiceRef, evidenceHash, proposer);
    }

    function setStatus(uint256 id, Status status) external {
        if (msg.sender != vault) revert NotVault();
        if (id >= _intents.length) revert UnknownIntent();
        _intents[id].status = status;
        emit IntentStatusChanged(id, status);
    }

    function get(uint256 id) external view returns (Intent memory) {
        if (id >= _intents.length) revert UnknownIntent();
        return _intents[id];
    }

    function count() external view returns (uint256) {
        return _intents.length;
    }
}
