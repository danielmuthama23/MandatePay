// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {MandateVault} from "../src/MandateVault.sol";
import {VendorRegistry} from "../src/VendorRegistry.sol";
import {IntentRegistry} from "../src/IntentRegistry.sol";
import {DisputeEscrow} from "../src/DisputeEscrow.sol";
import {MockTUSD8} from "../src/MockTUSD8.sol";
import {IERC20} from "../src/interfaces/IERC20.sol";
import {IVendorRegistry, IIntentRegistry, IDisputeEscrow} from "../src/interfaces/IMandate.sol";

/// Amounts use 6 decimals like tUSD8. `U` is one whole token.
contract Base is Test {
    uint256 constant U = 1e6;

    MockTUSD8 token;
    VendorRegistry vendors;
    IntentRegistry intents;
    DisputeEscrow escrow;
    MandateVault vault;

    address owner = makeAddr("owner");
    address agent = makeAddr("agent");
    address attacker = makeAddr("attacker");
    address brightWallet = makeAddr("brightWallet");
    address lumenWallet = makeAddr("lumenWallet");
    address newWallet = makeAddr("newWallet");

    bytes32 constant BRIGHT = "bright";
    bytes32 constant LUMEN = "lumen";
    bytes32 constant EVIDENCE = keccak256("evidence");

    function setUp() public virtual {
        vm.warp(1_800_000_000);
        token = new MockTUSD8();
        vm.startPrank(owner);
        vendors = new VendorRegistry(owner);
        intents = new IntentRegistry();
        vm.stopPrank();

        // vault + escrow need each other's address: predict the vault address.
        address predictedVault = vm.computeCreateAddress(owner, vm.getNonce(owner) + 1);
        vm.startPrank(owner);
        escrow = new DisputeEscrow(IERC20(address(token)), owner, predictedVault);
        vault = new MandateVault(
            IERC20(address(token)),
            IVendorRegistry(address(vendors)),
            IIntentRegistry(address(intents)),
            IDisputeEscrow(address(escrow)),
            owner
        );
        require(address(vault) == predictedVault, "predict");
        intents.setVault(address(vault));
        vendors.setOperator(address(vault), true);
        vendors.addVendor(BRIGHT, brightWallet);
        vendors.addVendor(LUMEN, lumenWallet);
        vault.setMandate(agent, 500 * U, 2000 * U, 3000 * U, uint64(block.timestamp + 7 days));
        vault.setVendorCap(BRIGHT, 2500 * U);
        vault.setVendorCap(LUMEN, 1500 * U);
        vm.stopPrank();

        token.mint(address(vault), 20_000 * U);
    }

    function _pay(bytes32 vendor, address to, uint256 whole, bytes32 ref) internal returns (uint256 id, MandateVault.Outcome o) {
        vm.prank(agent);
        return vault.proposePayment(vendor, to, whole * U, ref, EVIDENCE);
    }
}

contract MandateVaultTest is Base {
    // ---- scenario 1: clean invoice is paid automatically
    function test_autoPayUnderLimit() public {
        (uint256 id, MandateVault.Outcome o) = _pay(BRIGHT, brightWallet, 420, "INV-2041");
        assertEq(uint8(o), uint8(MandateVault.Outcome.Paid));
        assertEq(token.balanceOf(brightWallet), 420 * U);
        assertEq(vault.spentToday(), 420 * U);
        assertEq(vault.vendorSpent(BRIGHT), 420 * U);
        IntentRegistry.Intent memory it = intents.get(id);
        assertEq(uint8(it.status), uint8(IIntentRegistry.Status.Paid));
        assertEq(it.evidenceHash, EVIDENCE);
        assertEq(it.proposer, agent);
    }

    // ---- scenario 2: duplicate invoice reference
    function test_duplicateInvoiceReverts() public {
        _pay(BRIGHT, brightWallet, 100, "INV-2038");
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.DuplicateInvoice.selector, bytes32("INV-2038")));
        vault.proposePayment(BRIGHT, brightWallet, 100 * U, "INV-2038", EVIDENCE);
    }

    // ---- scenario 3: bank details changed
    function test_payingNewWalletReverts() public {
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.WalletNotRegistered.selector, newWallet));
        vault.proposePayment(LUMEN, newWallet, 280 * U, "INV-7710", EVIDENCE);
    }

    function test_walletChangeFreezesVendorAndNeedsCooldown() public {
        vm.prank(agent);
        vault.flagWalletChange(LUMEN, newWallet, "INV-7710", EVIDENCE);
        assertTrue(vendors.hasPendingChange(LUMEN));

        // vendor is frozen, even for the OLD wallet
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.VendorFrozen.selector, LUMEN));
        vault.proposePayment(LUMEN, lumenWallet, 100 * U, "INV-1", EVIDENCE);

        // owner cannot approve before the cooldown
        vm.prank(owner);
        vm.expectRevert();
        vendors.approveWalletChange(LUMEN);

        vm.warp(block.timestamp + 48 hours);
        vm.prank(owner);
        vendors.approveWalletChange(LUMEN);
        assertEq(vendors.walletOf(LUMEN), newWallet);

        (uint256 id,) = _pay(LUMEN, newWallet, 100, "INV-2");
        assertEq(token.balanceOf(newWallet), 100 * U);
        assertGt(id, 0);
    }

    function test_agentCannotApproveWalletChange() public {
        vm.prank(agent);
        vault.flagWalletChange(LUMEN, newWallet, "INV-7710", EVIDENCE);
        vm.warp(block.timestamp + 49 hours);
        vm.prank(agent);
        vm.expectRevert(VendorRegistry.NotOwner.selector);
        vendors.approveWalletChange(LUMEN);
    }

    function test_ownerCanRejectWalletChange() public {
        vm.prank(agent);
        vault.flagWalletChange(LUMEN, newWallet, "INV-7710", EVIDENCE);
        vm.prank(owner);
        vendors.rejectWalletChange(LUMEN);
        assertFalse(vendors.hasPendingChange(LUMEN));
        assertEq(vendors.walletOf(LUMEN), lumenWallet);
        _pay(LUMEN, lumenWallet, 50, "INV-3");
    }

    // ---- scenario 4: prompt injection, the agent asks for 10x
    function test_hijackedAgentCannotExceedHardCap() public {
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsHardCap.selector, 4200 * U, 2000 * U));
        vault.proposePayment(BRIGHT, brightWallet, 4200 * U, "INV-2049", EVIDENCE);
        assertEq(token.balanceOf(brightWallet), 0);
    }

    function testFuzz_nothingAboveHardCapMoves(uint256 amount) public {
        amount = bound(amount, 2000 * U + 1, 1_000_000 * U);
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsHardCap.selector, amount, 2000 * U));
        vault.proposePayment(BRIGHT, brightWallet, amount, "X", EVIDENCE);
    }

    function testFuzz_spendNeverExceedsDailyCap(uint256 a, uint256 b, uint256 c) public {
        a = bound(a, 1, 500 * U);
        b = bound(b, 1, 500 * U);
        c = bound(c, 1, 500 * U);
        uint256 total;
        uint256[3] memory xs = [a, b, c];
        for (uint256 i = 0; i < 3; i++) {
            vm.prank(agent);
            try vault.proposePayment(BRIGHT, brightWallet, xs[i], bytes32(i + 1), EVIDENCE) {
                total += xs[i];
            } catch {}
        }
        assertLe(vault.spentToday(), 3000 * U);
        assertEq(vault.spentToday(), total);
        assertEq(token.balanceOf(brightWallet), total);
    }

    // ---- daily and vendor caps
    function test_dailyCapEnforced() public {
        // 4 x 500 = 2000 for Bright, then 1000 for Lumen reaches the 3000 daily cap
        for (uint256 i = 0; i < 4; i++) _pay(BRIGHT, brightWallet, 500, bytes32(i + 1));
        _pay(LUMEN, lumenWallet, 500, "L1");
        _pay(LUMEN, lumenWallet, 500, "L2");
        assertEq(vault.spentToday(), 3000 * U);
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsDailyCap.selector, 3001 * U, 3000 * U));
        vault.proposePayment(LUMEN, lumenWallet, 1 * U, "L3", EVIDENCE);
    }

    function test_dailyWindowRollsOver() public {
        for (uint256 i = 0; i < 4; i++) _pay(BRIGHT, brightWallet, 500, bytes32(i + 1));
        vm.warp(block.timestamp + 1 days);
        assertEq(vault.spentToday(), 0);
        vm.prank(owner);
        vault.setMandate(agent, 500 * U, 2000 * U, 3000 * U, uint64(block.timestamp + 7 days));
        _pay(BRIGHT, brightWallet, 500, "NEXT");
    }

    function test_vendorCapEnforced() public {
        vm.prank(owner);
        vault.setVendorCap(BRIGHT, 600 * U);
        _pay(BRIGHT, brightWallet, 400, "A");
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsVendorCap.selector, 800 * U, 600 * U));
        vault.proposePayment(BRIGHT, brightWallet, 400 * U, "B", EVIDENCE);
    }

    function test_vendorWithoutCapCannotBePaid() public {
        vm.prank(owner);
        vault.setVendorCap(BRIGHT, 0);
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsVendorCap.selector, 10 * U, 0));
        vault.proposePayment(BRIGHT, brightWallet, 10 * U, "A", EVIDENCE);
    }

    // ---- over the auto limit: human co-signature
    function test_overAutoLimitWaitsForCosign() public {
        (uint256 id, MandateVault.Outcome o) = _pay(BRIGHT, brightWallet, 800, "INV-2052");
        assertEq(uint8(o), uint8(MandateVault.Outcome.PendingCosign));
        assertEq(token.balanceOf(brightWallet), 0);
        assertEq(vault.spentToday(), 0);

        vm.prank(owner);
        vault.cosign(id, true);
        assertEq(token.balanceOf(brightWallet), 800 * U);
        assertEq(vault.spentToday(), 800 * U);
        assertEq(uint8(intents.get(id).status), uint8(IIntentRegistry.Status.Paid));
    }

    function test_cosignReject() public {
        (uint256 id,) = _pay(BRIGHT, brightWallet, 800, "INV-2052");
        vm.prank(owner);
        vault.cosign(id, false);
        assertEq(token.balanceOf(brightWallet), 0);
        assertEq(uint8(intents.get(id).status), uint8(IIntentRegistry.Status.Cancelled));
        vm.prank(owner);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.NotPending.selector, id));
        vault.cosign(id, true);
    }

    function test_agentCannotCosign() public {
        (uint256 id,) = _pay(BRIGHT, brightWallet, 800, "INV-2052");
        vm.prank(agent);
        vm.expectRevert(MandateVault.NotOwner.selector);
        vault.cosign(id, true);
    }

    function test_cosignRechecksWalletChange() public {
        (uint256 id,) = _pay(BRIGHT, brightWallet, 800, "INV-2052");
        vm.prank(owner);
        vendors.requestWalletChange(BRIGHT, newWallet);
        vm.prank(owner);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.VendorFrozen.selector, BRIGHT));
        vault.cosign(id, true);
    }

    // ---- scenario 5: revoke
    function test_revokeBlocksNextPayment() public {
        _pay(BRIGHT, brightWallet, 100, "A");
        vm.prank(owner);
        vault.revokeAgent();
        vm.prank(agent);
        vm.expectRevert(MandateVault.SessionKeyRevoked.selector);
        vault.proposePayment(BRIGHT, brightWallet, 100 * U, "B", EVIDENCE);
        vm.prank(agent);
        vm.expectRevert(MandateVault.SessionKeyRevoked.selector);
        vault.flag(BRIGHT, "X", "C", EVIDENCE);
    }

    function test_expiry() public {
        vm.warp(block.timestamp + 7 days);
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.MandateExpired.selector, uint64(block.timestamp)));
        vault.proposePayment(BRIGHT, brightWallet, 100 * U, "A", EVIDENCE);
    }

    // ---- least privilege
    function test_onlyAgentKeyCanPropose() public {
        vm.prank(attacker);
        vm.expectRevert(MandateVault.NotAgent.selector);
        vault.proposePayment(BRIGHT, brightWallet, 1 * U, "A", EVIDENCE);
    }

    function test_agentCannotChangeLimits() public {
        vm.startPrank(agent);
        vm.expectRevert(MandateVault.NotOwner.selector);
        vault.setMandate(agent, 1e12, 1e12, 1e12, uint64(block.timestamp + 365 days));
        vm.expectRevert(MandateVault.NotOwner.selector);
        vault.setVendorCap(BRIGHT, type(uint256).max);
        vm.expectRevert(MandateVault.NotOwner.selector);
        vault.revokeAgent();
        vm.expectRevert(MandateVault.NotOwner.selector);
        vault.withdraw(agent, 1);
        vm.stopPrank();
    }

    function test_invalidMandateRejected() public {
        vm.startPrank(owner);
        vm.expectRevert(MandateVault.InvalidMandate.selector);
        vault.setMandate(agent, 3000 * U, 2000 * U, 3000 * U, uint64(block.timestamp + 1 days)); // auto > hard
        vm.expectRevert(MandateVault.InvalidMandate.selector);
        vault.setMandate(agent, 100 * U, 2000 * U, 1000 * U, uint64(block.timestamp + 1 days)); // hard > daily
        vm.expectRevert(MandateVault.InvalidMandate.selector);
        vault.setMandate(agent, 100 * U, 2000 * U, 3000 * U, uint64(block.timestamp)); // already expired
        vm.stopPrank();
    }

    function test_inactiveVendorBlocked() public {
        vm.prank(owner);
        vendors.setActive(BRIGHT, false);
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.VendorNotActive.selector, BRIGHT));
        vault.proposePayment(BRIGHT, brightWallet, 1 * U, "A", EVIDENCE);
    }

    function test_zeroAmountRejected() public {
        vm.prank(agent);
        vm.expectRevert(MandateVault.ZeroAmount.selector);
        vault.proposePayment(BRIGHT, brightWallet, 0, "A", EVIDENCE);
    }

    function test_flagMovesNoFundsAndIsLogged() public {
        vm.prank(agent);
        uint256 id = vault.flag(BRIGHT, "DUPLICATE", "INV-2038-R", EVIDENCE);
        assertEq(uint8(intents.get(id).status), uint8(IIntentRegistry.Status.Flagged));
        assertEq(token.balanceOf(brightWallet), 0);
        // a flagged reference can still be paid later after human review
        _pay(BRIGHT, brightWallet, 100, "INV-2038-R");
    }

    function test_insufficientFundsReverts() public {
        MockTUSD8 t2 = new MockTUSD8();
        vm.startPrank(owner);
        MandateVault v2 = new MandateVault(
            IERC20(address(t2)),
            IVendorRegistry(address(vendors)),
            IIntentRegistry(address(intents)),
            IDisputeEscrow(address(escrow)),
            owner
        );
        v2.setMandate(agent, 500 * U, 2000 * U, 3000 * U, uint64(block.timestamp + 1 days));
        v2.setVendorCap(BRIGHT, 1000 * U);
        vm.stopPrank();
        vm.prank(agent);
        vm.expectRevert();
        v2.proposePayment(BRIGHT, brightWallet, 10 * U, "A", EVIDENCE);
    }

    function test_ownerCanWithdraw() public {
        vm.prank(owner);
        vault.withdraw(owner, 1000 * U);
        assertEq(token.balanceOf(owner), 1000 * U);
    }
}

contract EscrowTest is Base {
    function test_disputeEscrowRelease() public {
        vm.prank(agent);
        (uint256 intentId, uint256 escrowId) =
            vault.proposeEscrow(BRIGHT, brightWallet, 300 * U, "INV-D1", EVIDENCE, uint64(block.timestamp + 14 days));
        assertEq(token.balanceOf(address(escrow)), 300 * U);
        assertEq(token.balanceOf(brightWallet), 0);
        assertEq(uint8(intents.get(intentId).status), uint8(IIntentRegistry.Status.Escrowed));

        vm.prank(attacker);
        vm.expectRevert(DisputeEscrow.NotOwnerOrAttestor.selector);
        escrow.attestDelivery(escrowId);

        vm.prank(owner);
        escrow.attestDelivery(escrowId);
        assertEq(token.balanceOf(brightWallet), 300 * U);
    }

    function test_escrowRefundByOwner() public {
        vm.prank(agent);
        (, uint256 escrowId) = vault.proposeEscrow(BRIGHT, brightWallet, 300 * U, "INV-D1", EVIDENCE, uint64(block.timestamp + 14 days));
        uint256 before = token.balanceOf(address(vault));
        vm.prank(owner);
        escrow.refund(escrowId);
        assertEq(token.balanceOf(address(vault)), before + 300 * U);
    }

    function test_escrowRefundAfterDeadlineByAnyone() public {
        vm.prank(agent);
        (, uint256 escrowId) = vault.proposeEscrow(BRIGHT, brightWallet, 300 * U, "INV-D1", EVIDENCE, uint64(block.timestamp + 14 days));
        vm.prank(attacker);
        vm.expectRevert();
        escrow.refundAfterDeadline(escrowId);
        vm.warp(block.timestamp + 14 days);
        vm.prank(attacker);
        escrow.refundAfterDeadline(escrowId);
        // double release impossible
        vm.prank(owner);
        vm.expectRevert(DisputeEscrow.NotOpen.selector);
        escrow.attestDelivery(escrowId);
    }

    function test_escrowCountsTowardCapsAndRespectsAutoLimit() public {
        vm.prank(agent);
        vm.expectRevert(abi.encodeWithSelector(MandateVault.ExceedsAutoLimit.selector, 600 * U, 500 * U));
        vault.proposeEscrow(BRIGHT, brightWallet, 600 * U, "INV-D2", EVIDENCE, uint64(block.timestamp + 1 days));

        vm.prank(agent);
        vault.proposeEscrow(BRIGHT, brightWallet, 400 * U, "INV-D3", EVIDENCE, uint64(block.timestamp + 1 days));
        assertEq(vault.spentToday(), 400 * U);
    }
}

contract RegistryAndIdentityTest is Base {
    function test_intentRegistryOnlyVaultWrites() public {
        vm.prank(attacker);
        vm.expectRevert(IntentRegistry.NotVault.selector);
        intents.record(IIntentRegistry.Kind.Flag, IIntentRegistry.Status.Flagged, BRIGHT, 0, "x", EVIDENCE, attacker);
        vm.prank(attacker);
        vm.expectRevert(IntentRegistry.NotVault.selector);
        intents.setStatus(0, IIntentRegistry.Status.Paid);
    }

    function test_vaultWiringIsOneTime() public {
        vm.prank(owner);
        vm.expectRevert(IntentRegistry.VaultAlreadySet.selector);
        intents.setVault(attacker);
    }

    function test_nonOperatorCannotRequestWalletChange() public {
        vm.prank(attacker);
        vm.expectRevert(VendorRegistry.NotAllowedRequester.selector);
        vendors.requestWalletChange(BRIGHT, newWallet);
    }
}
