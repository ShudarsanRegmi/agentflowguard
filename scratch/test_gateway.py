import subprocess
import json
import time
import sys
import os

# Set policies env variable
os.environ["AFG_POLICY_PATH"] = "/home/aparichit/Projects/AgentFlowGuard/Implementation/policies.yaml"

# Add parent path to path
sys.path.append("/home/aparichit/Projects/AgentFlowGuard")
from Implementation.core.session_state import initialize_session
initialize_session()

# Use the virtual environment Python
venv_python = "/home/aparichit/Projects/AgentFlowGuard/.venv/bin/python3"

# Gateway command
cmd = [
    venv_python,
    "/home/aparichit/Projects/AgentFlowGuard/Implementation/gateway.py",
    venv_python,
    "/home/aparichit/Projects/AgentFlowGuard/Experiment/crm/crm_mcp_server.py"
]

print("[*] Spawning gateway process...")
proc = subprocess.Popen(
    cmd,
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=sys.stderr,  # Inherit stderr to see gateway crash traceback directly!
    text=True
)

# Give process a moment to initialize
time.sleep(0.5)

# 1. Send tools/list request
print("\n[1] Sending tools/list...")
list_req = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
proc.stdin.write(json.dumps(list_req) + "\n")
proc.stdin.flush()

# Read response with timeout
print("[*] Waiting for tools/list response...")
line = proc.stdout.readline()
print(f"[*] Response: {line.strip()}")

# 2. Send query_crm_db tool call
print("\n[2] Sending crm-mcp_query_crm_db tool call...")
call_req = {
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
        "name": "crm-mcp_query_crm_db",
        "arguments": {
            "sql_query": "SELECT c.name, c.address FROM Customers c WHERE c.name LIKE '%Charlie Brown%'"
        }
    },
    "id": 2
}
proc.stdin.write(json.dumps(call_req) + "\n")
proc.stdin.flush()

print("[*] Waiting for query_crm_db response...")
line = proc.stdout.readline()
print(f"[*] Response: {line.strip()}")

# Clean up
print("\n[*] Terminating process...")
proc.terminate()
proc.wait()
print("[*] Done.")
