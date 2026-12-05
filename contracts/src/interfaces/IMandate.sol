// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IVendorRegistry {
    function isActive(bytes32 vendorId) external view returns (bool);
    function walletOf(bytes32 vendorId) external view returns (address);
    function hasPendingChange(bytes32 vendorId) external view returns (bool);
    function requestWalletChange(bytes32 vendorId, address newWallet) external;
}

interface IIntentRegistry {
    enum Kind { Payment, Flag, WalletChange, Escrow }
    enum Status { Paid, PendingCosign, Cancelled, Flagged, WalletChangeRequested, Escrowed }

    function record(
        Kind kind,
        Status status,
        bytes32 vendorId,
        uint256 amount,
        bytes32 invoiceRef,
        bytes32 evidenceHash,
        address proposer
    ) external returns (uint256 id);

    function setStatus(uint256 id, Status status) external;
}

interface IDisputeEscrow {
    function create(bytes32 vendorId, address beneficiary, uint256 amount, bytes32 invoiceRef, uint64 deadline)
        external
        returns (uint256 id);
}
