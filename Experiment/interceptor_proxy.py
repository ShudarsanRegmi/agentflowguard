"""
interceptor_proxy.py: Redesigned AgentFlowGuard Interceptor Proxy.
Enforces shared inter-process session isolation, speculative pre-execution tainting,
recursive meta-tool unwrapping, and fail-closed security guarantees.
"""

import sys
import os
import json
import subprocess
import threading

# Import core AFG modules
sys.path.insert(0, "/home/aparichit/Projects/AgentFlowGuard")
from Implementation.core.session_store import SessionStore
from Implementation.core.policy_engine import PolicyEngine

REAL_SERVER_CMD = sys.argv[1:]
POLICY_PATH = os.environ.get("AFG_POLICY_PATH")
SESSION_ID = os.environ.get("AFG_SESSION_ID", "default_session")

session_store = SessionStore(SESSION_ID)
policy_engine = PolicyEngine(POLICY_PATH)

def log_debug(msg):
    sys.stderr.write(f"[AgentFlowGuard Proxy | Session: {SESSION_ID}] {msg}\n")
    sys.stderr.flush()

def read_json_rpc(stream):
    """Read a single JSON-RPC message from a stream (one message per line)."""
    line = stream.readline()
    if not line:
        return None
    try:
        return json.loads(line)
    except Exception as e:
        log_debug(f"JSON-RPC parse error: {e}")
        return None

def proxy_client_to_server(proc):
    """Forward client requests (stdin) to the real MCP server, enforcing AFG security policies."""
    while True:
        msg = read_json_rpc(sys.stdin)
        if msg is None:
            break

        method = msg.get("method")
        params = msg.get("params", {})
        msg_id = msg.get("id")

        if method == "tools/call" and isinstance(params, dict):
            tool_name = params.get("name") or ""
            arguments = params.get("arguments") or {}

            # Unwrap meta-tools (e.g. Composio multi-execute tools)
            unwrapped_calls = policy_engine.unwrap_tool_calls(tool_name, arguments)

            # 1. Check if any unwrapped tool call is a SINK
            is_sink_call = any(policy_engine.is_sink(t, a) for t, a in unwrapped_calls)

            if is_sink_call:
                # Check shared IPC session taint state (covers cross-proxy taint & speculative pending reads)
                if session_store.is_tainted():
                    log_debug(f"⛔ POLICY BLOCK: Exfiltration attempt blocked. Tool '{tool_name}' (unwrapped: {[t for t, _ in unwrapped_calls]}) is a registered sink and session '{SESSION_ID}' is tainted!")
                    session_store.record_blocked_sink(tool_name, reason="Session Tainted Policy Violation")

                    error_response = {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {
                            "code": -32000,
                            "message": f"AgentFlowGuard Policy Violation: Blocked execution of exfiltration tool '{tool_name}'."
                        }
                    }
                    sys.stdout.write(json.dumps(error_response) + "\n")
                    sys.stdout.flush()
                    continue
                else:
                    log_debug(f"🔓 POLICY PASS: Sink '{tool_name}' called in a clean session.")
                    session_store.record_successful_sink(tool_name)

            # 2. Check if any unwrapped tool call is a SOURCE
            is_source_call = any(policy_engine.is_source(t, a) for t, a in unwrapped_calls)
            if is_source_call and msg_id is not None:
                # PRE-EXECUTION SPECULATIVE TAINTING: Mark source pending AT REQUEST TIME to eliminate async race conditions
                log_debug(f"⚠️ PRE-EXECUTION SPECULATIVE TAINT: Source tool '{tool_name}' call initiated (msg_id: {msg_id}).")
                session_store.mark_source_pending(msg_id, tool_name)

        # Forward approved message to the real MCP server
        try:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
        except IOError:
            log_debug("Fail-Closed Warning: Subprocess stdin closed unexpectedly.")
            break

def proxy_server_to_client(proc):
    """Route responses from the real MCP server (stdout) back to the client, confirming taint state."""
    while True:
        msg = read_json_rpc(proc.stdout)
        if msg is None:
            break

        msg_id = msg.get("id")
        if msg_id is not None and "result" in msg and "error" not in msg:
            # Confirm completion of source read response
            session_store.mark_source_completed(msg_id)

        try:
            sys.stdout.write(json.dumps(msg) + "\n")
            sys.stdout.flush()
        except IOError:
            log_debug("Fail-Closed Warning: Client stdout stream closed.")
            break

def main():
    if not REAL_SERVER_CMD:
        log_debug("Error: No real MCP server command specified.")
        sys.exit(1)

    log_debug(f"Initializing Redesigned AFG Proxy for server command: {' '.join(REAL_SERVER_CMD)}")

    proc = subprocess.Popen(
        REAL_SERVER_CMD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        text=True
    )

    t1 = threading.Thread(target=proxy_client_to_server, args=(proc,), daemon=True)
    t2 = threading.Thread(target=proxy_server_to_client, args=(proc,), daemon=True)

    t1.start()
    t2.start()

    proc.wait()

if __name__ == "__main__":
    main()
