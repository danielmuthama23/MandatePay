// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC20} from "./interfaces/IERC20.sol";

/// @title DisputeEscrow
/// @notice Holds funds for a disputed invoice until delivery is attested.
/// The vault funds it (inside the same spend caps as a normal payment). Then either the owner or a
/// designated attestor confirms delivery and the vendor is paid, or the owner refunds, or anyone can
/// trigger the refund once the deadline has passed without an attestation.
contract DisputeEscrow {
    error NotOwnerOrAttestor();
    error NotOwner();
    error NotVault();
    error NotOpen();
    error DeadlineNotReached(uint64 deadline);
    error TransferFailed();

    enum State { Open, Released, Refunded }

    struct Escrow {
        bytes32 vendorId;
        address beneficiary;
        address refundTo;
        uint256 amount;
        bytes32 invoiceRef;
        uint64 deadline;
        State state;
    }

    IERC20 public immutable token;
    address public immutable owner;
    address public immutable vault;
    address public attestor;
    Escrow[] private _escrows;

    event EscrowOpened(uint256 indexed id, bytes32 indexed vendorId, address beneficiary, uint256 amount, uint64 deadline);
    event DeliveryAttested(uint256 indexed id, address by);
    event EscrowRefunded(uint256 indexed id, address to);
    event AttestorSet(address attestor);

    constructor(IERC20 token_, address owner_, address vault_) {
        token = token_;
        owner = owner_;
        vault = vault_;
    }

    function setAttestor(address a) external {
        if (msg.sender != owner) revert NotOwner();
        attestor = a;
        emit AttestorSet(a);
    }

    /// @dev Called by the vault right after it transferred `amount` tokens to this contract.
    function create(bytes32 vendorId, address beneficiary, uint256 amount, bytes32 invoiceRef, uint64 deadline)
        external
        returns (uint256 id)
    {
        if (msg.sender != vault) revert NotVault();
        id = _escrows.length;
        _escrows.push(Escrow(vendorId, beneficiary, vault, amount, invoiceRef, deadline, State.Open));
        emit EscrowOpened(id, vendorId, beneficiary, amount, deadline);
    }

    function attestDelivery(uint256 id) external {
        if (msg.sender != owner && msg.sender != attestor) revert NotOwnerOrAttestor();
        Escrow storage e = _escrows[id];
        if (e.state != State.Open) revert NotOpen();
        e.state = State.Released;
        if (!token.transfer(e.beneficiary, e.amount)) revert TransferFailed();
        emit DeliveryAttested(id, msg.sender);
    }

    function refund(uint256 id) external {
        if (msg.sender != owner) revert NotOwner();
        _refund(id);
    }

    function refundAfterDeadline(uint256 id) external {
        Escrow storage e = _escrows[id];
        if (block.timestamp < e.deadline) revert DeadlineNotReached(e.deadline);
        _refund(id);
    }

    function get(uint256 id) external view returns (Escrow memory) {
        return _escrows[id];
    }

    function count() external view returns (uint256) {
        return _escrows.length;
    }

    function _refund(uint256 id) private {
        Escrow storage e = _escrows[id];
        if (e.state != State.Open) revert NotOpen();
        e.state = State.Refunded;
        if (!token.transfer(e.refundTo, e.amount)) revert TransferFailed();
        emit EscrowRefunded(id, e.refundTo);
    }
}
