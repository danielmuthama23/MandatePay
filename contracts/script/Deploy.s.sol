// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Script, console2} from "forge-std/Script.sol";
import {MandateVault} from "../src/MandateVault.sol";
import {VendorRegistry} from "../src/VendorRegistry.sol";
import {IntentRegistry} from "../src/IntentRegistry.sol";
import {DisputeEscrow} from "../src/DisputeEscrow.sol";
import {AgentIdentity} from "../src/AgentIdentity.sol";
import {MockTUSD8} from "../src/MockTUSD8.sol";
import {IERC20} from "../src/interfaces/IERC20.sol";
import {IVendorRegistry, IIntentRegistry, IDisputeEscrow} from "../src/interfaces/IMandate.sol";

/// Usage (see README):
///   forge script script/Deploy.s.sol --rpc-url $RPC_URL --broadcast
/// Env: DEPLOYER_PRIVATE_KEY, AGENT_ADDRESS, TUSD8_ADDRESS (optional; deploys a mock if unset),
///      BRIGHT_WALLET, LUMEN_WALLET (optional demo vendors), FUND_AMOUNT (whole tokens, default 10000).
contract Deploy is Script {
    uint256 constant U = 1e6;

    address public owner;
    address public agent;
    address public tokenAddr;
    bool public mockToken;
    VendorRegistry public vendors;
    IntentRegistry public intents;
    DisputeEscrow public escrow;
    MandateVault public vault;
    AgentIdentity public identity;

    function run() external {
        uint256 pk = vm.envUint("DEPLOYER_PRIVATE_KEY");
        owner = vm.addr(pk);
        agent = vm.envAddress("AGENT_ADDRESS");
        tokenAddr = vm.envOr("TUSD8_ADDRESS", address(0));

        vm.startBroadcast(pk);
        _deploy();
        _configure();
        _fund();
        vm.stopBroadcast();

        _report();
    }

    function _deploy() internal {
        if (tokenAddr == address(0)) {
            tokenAddr = address(new MockTUSD8());
            mockToken = true;
        }
        vendors = new VendorRegistry(owner);
        intents = new IntentRegistry();
        // the vault and the escrow reference each other, so predict the vault address
        address predictedVault = vm.computeCreateAddress(owner, vm.getNonce(owner) + 1);
        escrow = new DisputeEscrow(IERC20(tokenAddr), owner, predictedVault);
        vault = new MandateVault(
            IERC20(tokenAddr),
            IVendorRegistry(address(vendors)),
            IIntentRegistry(address(intents)),
            IDisputeEscrow(address(escrow)),
            owner
        );
        require(address(vault) == predictedVault, "vault address prediction failed");
        identity = new AgentIdentity();
    }

    function _configure() internal {
        address bright = vm.envOr("BRIGHT_WALLET", address(0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC));
        address lumen = vm.envOr("LUMEN_WALLET", address(0x90F79bf6EB2c4f870365E785982E1f101E93b906));
        intents.setVault(address(vault));
        vendors.setOperator(address(vault), true);
        vendors.addVendor("bright", bright);
        vendors.addVendor("lumen", lumen);
        vault.setMandate(agent, 500 * U, 2000 * U, 3000 * U, uint64(block.timestamp + 7 days));
        vault.setVendorCap("bright", 2500 * U);
        vault.setVendorCap("lumen", 1500 * U);
        identity.register(agent, "MandatePay AP Agent", "ipfs://replace-with-agent-card");
    }

    function _fund() internal {
        uint256 fund = vm.envOr("FUND_AMOUNT", uint256(10_000)) * U;
        if (mockToken) {
            MockTUSD8(tokenAddr).mint(address(vault), fund);
        } else if (fund > 0 && IERC20(tokenAddr).balanceOf(owner) >= fund) {
            IERC20(tokenAddr).transfer(address(vault), fund);
        }
    }

    function _report() internal {
        console2.log("tUSD8", tokenAddr);
        console2.log("VendorRegistry", address(vendors));
        console2.log("IntentRegistry", address(intents));
        console2.log("DisputeEscrow", address(escrow));
        console2.log("MandateVault", address(vault));
        console2.log("AgentIdentity", address(identity));

        string memory json = "deploy";
        vm.serializeUint(json, "chainId", block.chainid);
        vm.serializeAddress(json, "tUSD8", tokenAddr);
        vm.serializeAddress(json, "VendorRegistry", address(vendors));
        vm.serializeAddress(json, "IntentRegistry", address(intents));
        vm.serializeAddress(json, "DisputeEscrow", address(escrow));
        vm.serializeAddress(json, "AgentIdentity", address(identity));
        vm.serializeAddress(json, "Owner", owner);
        vm.serializeAddress(json, "Agent", agent);
        string memory out = vm.serializeAddress(json, "MandateVault", address(vault));
        vm.writeJson(out, string.concat("./deployments/", vm.toString(block.chainid), ".json"));
    }
}
