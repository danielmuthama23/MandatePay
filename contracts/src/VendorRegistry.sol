// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title VendorRegistry
/// @notice Allowlist of vendors and their payout wallets.
/// A wallet change is the classic "we changed our bank details" fraud, so it can never take effect
/// immediately: it needs a request, a 48 hour cooldown, and an explicit owner approval. While a change
/// is pending the vault refuses to pay that vendor at all.
contract VendorRegistry {
    error NotOwner();
    error NotAllowedRequester();
    error UnknownVendor();
    error VendorExists();
    error ZeroAddress();
    error NoPendingChange();
    error ChangeAlreadyPending();
    error CooldownActive(uint64 readyAt);

    uint64 public constant COOLDOWN = 48 hours;

    struct Vendor {
        address wallet;
        bool active;
        address pendingWallet;
        uint64 requestedAt;
    }

    address public immutable owner;
    /// @dev Operators (the vault) may REQUEST a change but can never approve one.
    mapping(address => bool) public operators;
    mapping(bytes32 => Vendor) private _vendors;

    event VendorAdded(bytes32 indexed vendorId, address wallet);
    event VendorActiveSet(bytes32 indexed vendorId, bool active);
    event OperatorSet(address indexed operator, bool allowed);
    event WalletChangeRequested(bytes32 indexed vendorId, address newWallet, uint64 readyAt);
    event WalletChangeApproved(bytes32 indexed vendorId, address newWallet);
    event WalletChangeRejected(bytes32 indexed vendorId, address rejectedWallet);

    constructor(address owner_) {
        if (owner_ == address(0)) revert ZeroAddress();
        owner = owner_;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    function setOperator(address operator, bool allowed) external onlyOwner {
        operators[operator] = allowed;
        emit OperatorSet(operator, allowed);
    }

    function addVendor(bytes32 vendorId, address wallet) external onlyOwner {
        if (wallet == address(0)) revert ZeroAddress();
        if (_vendors[vendorId].wallet != address(0)) revert VendorExists();
        _vendors[vendorId] = Vendor(wallet, true, address(0), 0);
        emit VendorAdded(vendorId, wallet);
    }

    function setActive(bytes32 vendorId, bool active) external onlyOwner {
        if (_vendors[vendorId].wallet == address(0)) revert UnknownVendor();
        _vendors[vendorId].active = active;
        emit VendorActiveSet(vendorId, active);
    }

    function requestWalletChange(bytes32 vendorId, address newWallet) external {
        if (msg.sender != owner && !operators[msg.sender]) revert NotAllowedRequester();
        Vendor storage v = _vendors[vendorId];
        if (v.wallet == address(0)) revert UnknownVendor();
        if (newWallet == address(0)) revert ZeroAddress();
        if (v.pendingWallet != address(0)) revert ChangeAlreadyPending();
        v.pendingWallet = newWallet;
        v.requestedAt = uint64(block.timestamp);
        emit WalletChangeRequested(vendorId, newWallet, uint64(block.timestamp) + COOLDOWN);
    }

    function approveWalletChange(bytes32 vendorId) external onlyOwner {
        Vendor storage v = _vendors[vendorId];
        if (v.pendingWallet == address(0)) revert NoPendingChange();
        uint64 readyAt = v.requestedAt + COOLDOWN;
        if (block.timestamp < readyAt) revert CooldownActive(readyAt);
        v.wallet = v.pendingWallet;
        v.pendingWallet = address(0);
        v.requestedAt = 0;
        emit WalletChangeApproved(vendorId, v.wallet);
    }

    function rejectWalletChange(bytes32 vendorId) external onlyOwner {
        Vendor storage v = _vendors[vendorId];
        if (v.pendingWallet == address(0)) revert NoPendingChange();
        emit WalletChangeRejected(vendorId, v.pendingWallet);
        v.pendingWallet = address(0);
        v.requestedAt = 0;
    }

    function walletOf(bytes32 vendorId) external view returns (address) {
        return _vendors[vendorId].wallet;
    }

    function isActive(bytes32 vendorId) external view returns (bool) {
        Vendor storage v = _vendors[vendorId];
        return v.wallet != address(0) && v.active;
    }

    function hasPendingChange(bytes32 vendorId) external view returns (bool) {
        return _vendors[vendorId].pendingWallet != address(0);
    }

    function pendingChange(bytes32 vendorId) external view returns (address newWallet, uint64 readyAt) {
        Vendor storage v = _vendors[vendorId];
        newWallet = v.pendingWallet;
        readyAt = newWallet == address(0) ? 0 : v.requestedAt + COOLDOWN;
    }
}
