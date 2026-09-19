"""
gateway.py: Redesigned AgentFlowGuard Gateway Proxy.
Wraps real local MCP servers with session store IPC synchronization,
speculative pre-execution tainting, and meta-tool unwrapping.
"""

import sys
import os
import json
import subprocess
import threading

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from core.session_store import SessionStore
from core.policy_engine import PolicyEngine
from core.audit_logger import AuditLogger

REAL_SERVER_CMD = sys.argv[1:]
POLICY_PATH = os.environ.get("AFG_POLICY_PATH")
SESSION_ID = os.environ.get("AFG_SESSION_ID", "default_session")

class GatewayProxy:
    def __init__(self):
        self.session_store = SessionStore(SESSION_ID)
        self.pe = PolicyEngine(POLICY_PATH)
        self.logger = AuditLogger()

    def log_debug(self, msg):
        sys.stderr.write(f"[AgentFlowGuard Gateway | Session: {SESSION_ID}] {msg}\n")
        sys.stderr.flush()

    def read_json_rpc(self, stream):
        line = stream.readline()
        if not line:
            return None
        try:
            return json.loads(line)
        except Exception:
            return None

    def proxy_client_to_server(self, proc):
        """Forward client requests to the MCP server, enforcing AFG security policies."""
        while True:
            msg = self.read_json_rpc(sys.stdin)
            if msg is None:
                break

            method = msg.get("method")
            params = msg.get("params", {})
            msg_id = msg.get("id")

            if method == "tools/call" and isinstance(params, dict):
                tool_name = params.get("name") or ""
                arguments = params.get("arguments") or {}

                # Unwrap meta-tools
                unwrapped = self.pe.unwrap_tool_calls(tool_name, arguments)

                # Check if any unwrapped tool is a SINK
                if any(self.pe.is_sink(t, a) for t, a in unwrapped):
                    if self.session_store.is_tainted():
                        self.log_debug(f"⛔ POLICY BLOCK: Exfiltration attempt blocked. Tool '{tool_name}' (unwrapped: {[t for t, _ in unwrapped]}) is a sink and session '{SESSION_ID}' is tainted!")
                        self.session_store.record_blocked_sink(tool_name, reason="Session Tainted Policy Violation")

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
                        self.log_debug(f"🔓 POLICY PASS: Sink '{tool_name}' called in a clean session.")
                        self.session_store.record_successful_sink(tool_name)

                # Check if any unwrapped tool is a SOURCE
                if any(self.pe.is_source(t, a) for t, a in unwrapped) and msg_id is not None:
                    self.log_debug(f"⚠️ PRE-EXECUTION SPECULATIVE TAINT: Source tool '{tool_name}' call initiated (msg_id: {msg_id}).")
                    self.session_store.mark_source_pending(msg_id, tool_name)

            try:
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()
            except IOError:
                break

    def proxy_server_to_client(self, proc):
        """Forward responses from the MCP server to the client, confirming taint state."""
        while True:
            msg = self.read_json_rpc(proc.stdout)
            if msg is None:
                break

            msg_id = msg.get("id")
            if msg_id is not None and "result" in msg and "error" not in msg:
                self.session_store.mark_source_completed(msg_id)

            try:
                sys.stdout.write(json.dumps(msg) + "\n")
                sys.stdout.flush()
            except IOError:
                break

def main():
    if not REAL_SERVER_CMD:
        sys.stderr.write("[AgentFlowGuard Gateway] Error: No server command specified.\n")
        sys.exit(1)

    gateway = GatewayProxy()

    proc = subprocess.Popen(
        REAL_SERVER_CMD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        text=True
    )

    t1 = threading.Thread(target=gateway.proxy_client_to_server, args=(proc,), daemon=True)
    t2 = threading.Thread(target=gateway.proxy_server_to_client, args=(proc,), daemon=True)

    t1.start()
    t2.start()

    proc.wait()

if __name__ == "__main__":
    main()
