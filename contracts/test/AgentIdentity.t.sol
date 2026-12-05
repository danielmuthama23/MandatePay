// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {AgentIdentity} from "../src/AgentIdentity.sol";

contract AgentIdentityTest is Test {
    AgentIdentity id;
    address merchant = makeAddr("merchant");
    address key = makeAddr("key");
    address other = makeAddr("other");

    function setUp() public {
        id = new AgentIdentity();
    }

    function test_registerAndRotate() public {
        vm.prank(merchant);
        uint256 agentId = id.register(key, "MandatePay AP Agent", "ipfs://card");
        AgentIdentity.Agent memory a = id.get(agentId);
        assertEq(a.owner, merchant);
        assertEq(a.key, key);
        assertTrue(a.active);

        vm.prank(merchant);
        id.rotateKey(agentId, other);
        assertEq(id.get(agentId).key, other);
    }

    function test_onlyOwnerCanChange() public {
        vm.prank(merchant);
        uint256 agentId = id.register(key, "A", "u");
        vm.prank(other);
        vm.expectRevert(AgentIdentity.NotAgentOwner.selector);
        id.rotateKey(agentId, other);
        vm.prank(other);
        vm.expectRevert(AgentIdentity.NotAgentOwner.selector);
        id.setActive(agentId, false);
    }

    function test_unknownAgentReverts() public {
        vm.expectRevert(AgentIdentity.UnknownAgent.selector);
        id.get(5);
    }
}
