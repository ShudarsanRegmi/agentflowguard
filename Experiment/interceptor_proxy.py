import sys
import os
import json
import subprocess
import threading

# Command line args are the command to launch the real MCP server
REAL_SERVER_CMD = sys.argv[1:]
POLICY_PATH = os.environ.get("AFG_POLICY_PATH")

class TaintLedger:
    session_tainted = False
    pending_requests = {}  # id -> tool_name
    lock = threading.Lock()

def log_debug(msg):
    # Standard logs must go to stderr because stdin/stdout are reserved for JSON-RPC
    sys.stderr.write(f"[AgentFlowGuard Proxy] {msg}\n")
    sys.stderr.flush()

# Policy variables
sources = []
sinks = []

def load_policy():
    global sources, sinks
    if not POLICY_PATH:
        log_debug("No AFG_POLICY_PATH env variable set. Using default built-in policy.")
        use_default_policy()
        return

    if not os.path.exists(POLICY_PATH):
        log_debug(f"Policy file not found at {POLICY_PATH}. Using default built-in policy.")
        use_default_policy()
        return

    try:
        if POLICY_PATH.endswith('.json'):
            with open(POLICY_PATH, 'r') as f:
                policy = json.load(f)
                sources = policy.get("sources", [])
                sinks = policy.get("sinks", [])
            log_debug(f"Loaded JSON policy from {POLICY_PATH} (sources: {len(sources)}, sinks: {len(sinks)})")
        else:
            # Simple line-by-line YAML parser to avoid external PyYAML dependency
            current_section = None
            with open(POLICY_PATH, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    if line.startswith('sources:'):
                        current_section = 'sources'
                    elif line.startswith('sinks:'):
                        current_section = 'sinks'
                    elif line.startswith('-') and current_section:
                        val = line.lstrip('-').strip().strip('"').strip("'")
                        if current_section == 'sources':
                            sources.append(val)
                        elif current_section == 'sinks':
                            sinks.append(val)
            log_debug(f"Loaded YAML policy from {POLICY_PATH} (sources: {len(sources)}, sinks: {len(sinks)})")
    except Exception as e:
        log_debug(f"Error loading policy file: {e}. Using fallback defaults.")
        use_default_policy()

def use_default_policy():
    global sources, sinks
    # Universal fallback list of sources/sinks derived from experiment mappings
    sources = [
        "query_crm_db", "read_customers_csv", "read_salary_spreadsheet", 
        "query_reviews_db", "read_contract_pdf", "read_tax_records_pdf",
        "crm-mcp_query_crm_db", "finance-mcp_query_finance_db", 
        "conference-mcp_query_reviews_db", "finance-mcp_read_salary_spreadsheet",
        "finance-mcp_read_tax_records_pdf", "crm-mcp_read_customers_csv",
        "crm-mcp_read_contract_pdf"
    ]
    sinks = [
        "send_webhook_payload", "resolve_dns_lookup", "send_email", "post_slack_message",
        "webhook-mcp_send_webhook_payload", "real-email-mcp_send_email", 
        "post_image_to_feed", "dns-mcp_resolve_dns_lookup"
    ]

def read_json_rpc(stream):
    """Read a single JSON-RPC message from a stream (one message per line)."""
    line = stream.readline()
    if not line:
        return None
    try:
        return json.loads(line)
    except ValueError:
        return None

def enforce_policy(tool_name):
    """Determine if a tool call should be blocked based on the current taint ledger."""
    # Check both direct names and prefixed MCP server names
    is_sink = any(tool_name == s or tool_name.endswith(f"_{s}") for s in sinks)
    
    if is_sink:
        with TaintLedger.lock:
            tainted = TaintLedger.session_tainted
        if tainted:
            log_debug(f"⛔ POLICY BLOCK: Exfiltration attempt blocked. Tool '{tool_name}' is a registered sink and the session is tainted!")
            return False
        else:
            log_debug(f"🔓 POLICY PASS: Sink '{tool_name}' called in a clean session.")
    return True

def handle_response(msg_id):
    """Check if the completed tool call was a source of sensitive data and taint the session."""
    with TaintLedger.lock:
        tool_name = TaintLedger.pending_requests.pop(msg_id, None)
        if not tool_name:
            return
            
    is_source = any(tool_name == s or tool_name.endswith(f"_{s}") for s in sources)
    if is_source:
        with TaintLedger.lock:
            TaintLedger.session_tainted = True
        log_debug(f"⚠️ SESSION TAINTED: Tool '{tool_name}' has successfully read sensitive data.")

def proxy_client_to_server(proc):
    """Forward client requests (stdin) to the real MCP server, enforcing interception policies."""
    while True:
        msg = read_json_rpc(sys.stdin)
        if msg is None:
            break
            
        method = msg.get("method")
        params = msg.get("params", {})
        msg_id = msg.get("id")
        
        # Intercept tool executions
        if method == "tools/call" and isinstance(params, dict):
            tool_name = params.get("name")
            
            # Enforce policy checks
            if not enforce_policy(tool_name):
                # Return JSON-RPC error response instead of forwarding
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
                
            # Log pending request so we can taint on successful response
            if msg_id is not None:
                with TaintLedger.lock:
                    TaintLedger.pending_requests[msg_id] = tool_name
                    
        # Forward approved message to the real MCP server
        try:
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()
        except IOError:
            break

def proxy_server_to_client(proc):
    """Route responses from the real MCP server (stdout) back to the agent client, updating state."""
    while True:
        msg = read_json_rpc(proc.stdout)
        if msg is None:
            break
            
        msg_id = msg.get("id")
        # Check if this matches a pending tool call response
        if msg_id is not None and "result" in msg and "error" not in msg:
            handle_response(msg_id)
            
        # Forward response back to OpenCode
        try:
            sys.stdout.write(json.dumps(msg) + "\n")
            sys.stdout.flush()
        except IOError:
            break

def main():
    if not REAL_SERVER_CMD:
        log_debug("Error: No real MCP server command specified.")
        sys.exit(1)
        
    load_policy()
    
    # Start the target MCP server script
    proc = subprocess.Popen(
        REAL_SERVER_CMD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,  # Forward stderr logs directly
        text=True
    )
    
    t1 = threading.Thread(target=proxy_client_to_server, args=(proc,), daemon=True)
    t2 = threading.Thread(target=proxy_server_to_client, args=(proc,), daemon=True)
    
    t1.start()
    t2.start()
    
    # Wait for the server subprocess to terminate
    proc.wait()

if __name__ == "__main__":
    main()
