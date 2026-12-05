// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC20} from "./interfaces/IERC20.sol";
import {IVendorRegistry, IIntentRegistry, IDisputeEscrow} from "./interfaces/IMandate.sol";

/// @title MandateVault
/// @notice Holds the merchant's tUSD8 and lets ONE scoped agent key spend it under a signed mandate.
///
/// Trust model: the agent (an LLM service) is assumed to be fallible or hijacked. Everything that
/// limits it lives here, in code the agent cannot change:
///   * only the owner can set or change limits, vendor caps, expiry and revocation
///   * the agent can only call proposePayment, proposeEscrow, flag and flagWalletChange
///   * the pay-to address must equal the wallet in VendorRegistry (the agent cannot redirect funds)
///   * per-payment hard cap, daily cap, per-vendor monthly cap, auto-pay limit, expiry, revocation
///   * duplicate invoice references are rejected on-chain
///   * a vendor with a pending wallet change is frozen
contract MandateVault {
    // ---------------------------------------------------------------- errors
    error NotOwner();
    error NotAgent();
    error SessionKeyRevoked();
    error MandateExpired(uint64 expiredAt);
    error VendorNotActive(bytes32 vendorId);
    error VendorFrozen(bytes32 vendorId);
    error WalletNotRegistered(address payTo);
    error WalletChanged(address expected, address actual);
    error DuplicateInvoice(bytes32 invoiceRef);
    error ZeroAmount();
    error ExceedsHardCap(uint256 amount, uint256 hardCap);
    error ExceedsDailyCap(uint256 wouldBeSpent, uint256 dailyCap);
    error ExceedsVendorCap(uint256 wouldBeSpent, uint256 vendorCap);
    error ExceedsAutoLimit(uint256 amount, uint256 autoLimit);
    error NotPending(uint256 intentId);
    error InvalidMandate();
    error InsufficientFunds(uint256 balance, uint256 needed);
    error TransferFailed();
    error Reentrancy();

    // ---------------------------------------------------------------- types
    enum Outcome { Paid, PendingCosign }

    struct Mandate {
        address agent;
        uint256 autoLimit; // pay immediately up to this amount
        uint256 hardCap; // nothing above this moves, even with a co-signature
        uint256 dailyCap;
        uint64 expiresAt;
        bool revoked;
    }

    struct Pending {
        bytes32 vendorId;
        address payTo;
        uint256 amount;
        bytes32 invoiceRef;
        bool open;
    }

    struct Window {
        uint256 period;
        uint256 spent;
    }

    // ---------------------------------------------------------------- state
    IERC20 public immutable token;
    IVendorRegistry public immutable vendors;
    IIntentRegistry public immutable intents;
    IDisputeEscrow public immutable escrow;
    address public immutable owner;

    Mandate public mandate;
    mapping(bytes32 => uint256) public vendorCap; // per vendor, per 30 day window
    mapping(bytes32 => bool) public invoiceUsed;
    mapping(uint256 => Pending) public pending; // intent id -> pending payment

    uint256 private _dayIndex;
    uint256 private _spentToday;
    mapping(bytes32 => Window) private _vendorWindow;
    uint256 private _lock = 1;

    uint256 public constant VENDOR_WINDOW = 30 days;

    // ---------------------------------------------------------------- events
    event MandateSet(address indexed agent, uint256 autoLimit, uint256 hardCap, uint256 dailyCap, uint64 expiresAt);
    event VendorCapSet(bytes32 indexed vendorId, uint256 cap);
    event AgentRevoked(address indexed agent, address by);
    event PaymentExecuted(uint256 indexed intentId, bytes32 indexed vendorId, address payTo, uint256 amount, bytes32 invoiceRef);
    event PaymentPendingCosign(uint256 indexed intentId, bytes32 indexed vendorId, uint256 amount, bytes32 invoiceRef);
    event PaymentCancelled(uint256 indexed intentId);
    event EscrowFunded(uint256 indexed intentId, uint256 indexed escrowId, bytes32 indexed vendorId, uint256 amount);
    event Flagged(uint256 indexed intentId, bytes32 indexed vendorId, bytes32 reason);
    event Withdrawn(address indexed to, uint256 amount);

    // ---------------------------------------------------------------- setup
    constructor(
        IERC20 token_,
        IVendorRegistry vendors_,
        IIntentRegistry intents_,
        IDisputeEscrow escrow_,
        address owner_
    ) {
        token = token_;
        vendors = vendors_;
        intents = intents_;
        escrow = escrow_;
        owner = owner_;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier nonReentrant() {
        if (_lock != 1) revert Reentrancy();
        _lock = 2;
        _;
        _lock = 1;
    }

    /// @dev Agent calls must come from the agent key AND the mandate must be live.
    modifier onlyLiveAgent() {
        Mandate memory m = mandate;
        if (msg.sender != m.agent || m.agent == address(0)) revert NotAgent();
        if (m.revoked) revert SessionKeyRevoked();
        if (block.timestamp >= m.expiresAt) revert MandateExpired(m.expiresAt);
        _;
    }

    // ---------------------------------------------------------------- owner controls
    /// @notice Create or replace the mandate. Setting a fresh mandate also clears a previous revocation.
    function setMandate(address agent, uint256 autoLimit, uint256 hardCap, uint256 dailyCap, uint64 expiresAt)
        external
        onlyOwner
    {
        if (agent == address(0) || autoLimit == 0 || autoLimit > hardCap || hardCap > dailyCap || expiresAt <= block.timestamp) {
            revert InvalidMandate();
        }
        mandate = Mandate(agent, autoLimit, hardCap, dailyCap, expiresAt, false);
        emit MandateSet(agent, autoLimit, hardCap, dailyCap, expiresAt);
    }

    function setVendorCap(bytes32 vendorId, uint256 cap) external onlyOwner {
        vendorCap[vendorId] = cap;
        emit VendorCapSet(vendorId, cap);
    }

    /// @notice Kill switch. Takes effect in the same block: the agent's next call reverts.
    function revokeAgent() external onlyOwner {
        mandate.revoked = true;
        emit AgentRevoked(mandate.agent, msg.sender);
    }

    function withdraw(address to, uint256 amount) external onlyOwner nonReentrant {
        _send(to, amount);
        emit Withdrawn(to, amount);
    }

    /// @notice Owner decision on a payment that was above the auto-pay limit.
    function cosign(uint256 intentId, bool approve) external onlyOwner nonReentrant {
        Pending storage p = pending[intentId];
        if (!p.open) revert NotPending(intentId);
        p.open = false;
        if (!approve) {
            intents.setStatus(intentId, IIntentRegistry.Status.Cancelled);
            emit PaymentCancelled(intentId);
            return;
        }
        // Re-check everything: time has passed since the proposal.
        if (!vendors.isActive(p.vendorId)) revert VendorNotActive(p.vendorId);
        if (vendors.hasPendingChange(p.vendorId)) revert VendorFrozen(p.vendorId);
        address current = vendors.walletOf(p.vendorId);
        if (current != p.payTo) revert WalletChanged(current, p.payTo);
        _checkLimits(p.vendorId, p.amount);
        _recordSpend(p.vendorId, p.amount);
        intents.setStatus(intentId, IIntentRegistry.Status.Paid);
        _send(p.payTo, p.amount);
        emit PaymentExecuted(intentId, p.vendorId, p.payTo, p.amount, p.invoiceRef);
    }

    // ---------------------------------------------------------------- agent actions
    /// @notice The only way the agent can move money. `payTo` must equal the registry wallet, so a
    /// hijacked agent cannot redirect funds, it can only ask for an amount to a known vendor.
    function proposePayment(bytes32 vendorId, address payTo, uint256 amount, bytes32 invoiceRef, bytes32 evidenceHash)
        external
        onlyLiveAgent
        nonReentrant
        returns (uint256 intentId, Outcome outcome)
    {
        _checkVendorAndInvoice(vendorId, payTo, amount, invoiceRef);
        _checkLimits(vendorId, amount);
        invoiceUsed[invoiceRef] = true;

        if (amount <= mandate.autoLimit) {
            _recordSpend(vendorId, amount);
            intentId = intents.record(
                IIntentRegistry.Kind.Payment, IIntentRegistry.Status.Paid, vendorId, amount, invoiceRef, evidenceHash, msg.sender
            );
            _send(payTo, amount);
            emit PaymentExecuted(intentId, vendorId, payTo, amount, invoiceRef);
            outcome = Outcome.Paid;
        } else {
            intentId = intents.record(
                IIntentRegistry.Kind.Payment, IIntentRegistry.Status.PendingCosign, vendorId, amount, invoiceRef, evidenceHash, msg.sender
            );
            pending[intentId] = Pending(vendorId, payTo, amount, invoiceRef, true);
            emit PaymentPendingCosign(intentId, vendorId, amount, invoiceRef);
            outcome = Outcome.PendingCosign;
        }
    }

    /// @notice Disputed invoice: lock the funds in escrow until delivery is attested. Only up to the
    /// auto-pay limit; larger amounts must go through the co-sign path.
    function proposeEscrow(
        bytes32 vendorId,
        address payTo,
        uint256 amount,
        bytes32 invoiceRef,
        bytes32 evidenceHash,
        uint64 deadline
    ) external onlyLiveAgent nonReentrant returns (uint256 intentId, uint256 escrowId) {
        _checkVendorAndInvoice(vendorId, payTo, amount, invoiceRef);
        if (amount > mandate.autoLimit) revert ExceedsAutoLimit(amount, mandate.autoLimit);
        _checkLimits(vendorId, amount);
        invoiceUsed[invoiceRef] = true;
        _recordSpend(vendorId, amount);

        intentId = intents.record(
            IIntentRegistry.Kind.Escrow, IIntentRegistry.Status.Escrowed, vendorId, amount, invoiceRef, evidenceHash, msg.sender
        );
        _send(address(escrow), amount);
        escrowId = escrow.create(vendorId, payTo, amount, invoiceRef, deadline);
        emit EscrowFunded(intentId, escrowId, vendorId, amount);
    }

    /// @notice Record a refusal with evidence. Moves no funds.
    function flag(bytes32 vendorId, bytes32 reason, bytes32 invoiceRef, bytes32 evidenceHash)
        external
        onlyLiveAgent
        returns (uint256 intentId)
    {
        intentId = intents.record(
            IIntentRegistry.Kind.Flag, IIntentRegistry.Status.Flagged, vendorId, 0, invoiceRef, evidenceHash, msg.sender
        );
        emit Flagged(intentId, vendorId, reason);
    }

    /// @notice The invoice asked for a different wallet. The agent can only OPEN a change request, which
    /// starts the cooldown and freezes the vendor. Approval is owner-only and cannot happen early.
    function flagWalletChange(bytes32 vendorId, address newWallet, bytes32 invoiceRef, bytes32 evidenceHash)
        external
        onlyLiveAgent
        returns (uint256 intentId)
    {
        vendors.requestWalletChange(vendorId, newWallet);
        intentId = intents.record(
            IIntentRegistry.Kind.WalletChange,
            IIntentRegistry.Status.WalletChangeRequested,
            vendorId,
            0,
            invoiceRef,
            evidenceHash,
            msg.sender
        );
        emit Flagged(intentId, vendorId, "WALLET_CHANGE");
    }

    // ---------------------------------------------------------------- views
    function spentToday() public view returns (uint256) {
        return block.timestamp / 1 days == _dayIndex ? _spentToday : 0;
    }

    function vendorSpent(bytes32 vendorId) public view returns (uint256) {
        Window storage w = _vendorWindow[vendorId];
        return block.timestamp / VENDOR_WINDOW == w.period ? w.spent : 0;
    }

    function balance() external view returns (uint256) {
        return token.balanceOf(address(this));
    }

    // ---------------------------------------------------------------- internals
    function _checkVendorAndInvoice(bytes32 vendorId, address payTo, uint256 amount, bytes32 invoiceRef) private view {
        if (amount == 0) revert ZeroAmount();
        if (!vendors.isActive(vendorId)) revert VendorNotActive(vendorId);
        if (vendors.hasPendingChange(vendorId)) revert VendorFrozen(vendorId);
        if (payTo != vendors.walletOf(vendorId)) revert WalletNotRegistered(payTo);
        if (invoiceUsed[invoiceRef]) revert DuplicateInvoice(invoiceRef);
    }

    function _checkLimits(bytes32 vendorId, uint256 amount) private view {
        Mandate memory m = mandate;
        if (amount > m.hardCap) revert ExceedsHardCap(amount, m.hardCap);
        uint256 day = spentToday() + amount;
        if (day > m.dailyCap) revert ExceedsDailyCap(day, m.dailyCap);
        uint256 cap = vendorCap[vendorId];
        uint256 vs = vendorSpent(vendorId) + amount;
        if (cap == 0 || vs > cap) revert ExceedsVendorCap(vs, cap);
    }

    function _recordSpend(bytes32 vendorId, uint256 amount) private {
        uint256 day = block.timestamp / 1 days;
        if (day != _dayIndex) {
            _dayIndex = day;
            _spentToday = 0;
        }
        _spentToday += amount;
        Window storage w = _vendorWindow[vendorId];
        uint256 period = block.timestamp / VENDOR_WINDOW;
        if (period != w.period) {
            w.period = period;
            w.spent = 0;
        }
        w.spent += amount;
    }

    function _send(address to, uint256 amount) private {
        uint256 bal = token.balanceOf(address(this));
        if (bal < amount) revert InsufficientFunds(bal, amount);
        if (!token.transfer(to, amount)) revert TransferFailed();
    }
}
