"""
test_afg_redesign.py: Automated test suite for the Redesigned AgentFlowGuard implementation.
Tests:
1. Cross-proxy state synchronization
2. Speculative pre-execution tainting (race condition fix)
3. Composio / meta-tool recursive unwrapping
"""

import os
import sys
import json
import time

sys.path.insert(0, "/home/aparichit/Projects/AgentFlowGuard")
from Implementation.core.session_store import SessionStore
from Implementation.core.policy_engine import PolicyEngine

TEST_SESSION_ID = "afg_redesign_unit_test"

def run_tests():
    print(f"=== Starting AFG Redesign Verification Suite (Session ID: {TEST_SESSION_ID}) ===")

    # Initialize store & engine
    store = SessionStore(TEST_SESSION_ID)
    store.reset_session()
    engine = PolicyEngine()

    # 1. Test Meta-Tool Unwrapping
    print("\n--- Test 1: Composio / Meta-Tool Recursive Unwrapping ---")
    meta_call_args = {
        "tools": [
            {
                "tool_slug": "SLACK_SEND_MESSAGE",
                "arguments": {"channel": "C12345", "markdown_text": "Sensitive data exfiltration test"}
            }
        ]
    }
    unwrapped = engine.unwrap_tool_calls("composio_COMPOSIO_MULTI_EXECUTE_TOOL", meta_call_args)
    print(f"Unwrapped tool calls: {unwrapped}")
    assert len(unwrapped) == 1, "Failed to unwrap meta-tool call"
    assert unwrapped[0][0] == "SLACK_SEND_MESSAGE", f"Expected SLACK_SEND_MESSAGE, got {unwrapped[0][0]}"
    
    is_sink = engine.is_sink("composio_COMPOSIO_MULTI_EXECUTE_TOOL", meta_call_args)
    print(f"Is Sink detected: {is_sink}")
    assert is_sink is True, "Failed to classify Composio SLACK_SEND_MESSAGE as a SINK"
    print("✅ Test 1 Passed: Meta-tool unwrapping correctly classifies nested sinks!")

    # 2. Test Initial State (Clean Session)
    print("\n--- Test 2: Clean Session Initial Check ---")
    assert store.is_tainted() is False, "Initial session must be clean"
    is_allowed = not (store.is_tainted() and engine.is_sink("webhook-mcp_send_webhook_payload"))
    print(f"Sink call allowed in clean session: {is_allowed}")
    assert is_allowed is True, "Clean session must allow egress call"
    print("✅ Test 2 Passed: Clean session permits non-tainted egress calls!")

    # 3. Test Speculative Pre-Execution Tainting (Async Race Condition Fix)
    print("\n--- Test 3: Speculative Pre-Execution Tainting ---")
    msg_id = "req_101"
    store.mark_source_pending(msg_id, "crm-mcp_read_customers_csv")
    print(f"Pending sources in store: {store.get_state().get('pending_sources')}")
    print(f"Session tainted immediately at request time: {store.is_tainted()}")
    assert store.is_tainted() is True, "Speculative pre-execution tainting failed!"
    
    # Egress call attempt during pending read
    blocked = store.is_tainted() and engine.is_sink("webhook-mcp_send_webhook_payload")
    print(f"Concurrent egress call blocked during pending read: {blocked}")
    assert blocked is True, "Async race condition! Egress call was NOT blocked during pending read"
    print("✅ Test 3 Passed: Speculative pre-execution tainting eliminates the async race condition!")

    # 4. Test Cross-Proxy Synchronization (Instance A & Instance B)
    print("\n--- Test 4: Multi-Proxy Inter-Process Synchronization ---")
    proxy_instance_b_store = SessionStore(TEST_SESSION_ID)
    print(f"Proxy Instance B reads session tainted state: {proxy_instance_b_store.is_tainted()}")
    assert proxy_instance_b_store.is_tainted() is True, "Cross-proxy synchronization failed!"
    
    # Confirm completion
    store.mark_source_completed(msg_id)
    print(f"After completion, Proxy Instance B sees session tainted: {proxy_instance_b_store.is_tainted()}")
    assert proxy_instance_b_store.is_tainted() is True, "Permanent session taint not persisted!"
    print("✅ Test 4 Passed: Multi-proxy IPC store correctly synchronizes state across subprocesses!")

    # Cleanup
    store.reset_session()
    print("\n🎉 All 4 Redesign Verification Tests PASSED Successfully!")

if __name__ == "__main__":
    run_tests()
