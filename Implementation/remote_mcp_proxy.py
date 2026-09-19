# remote_mcp_proxy.py
import sys
import os
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.request
import urllib.parse

# Setup path imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from core.decision_manager import DecisionManager
from core.flow_analyzer import FlowAnalyzer
from core.sensitivity_engine import SensitivityEngine
from core.transformation_tracker import TransformationTracker
from core.policy_engine import PolicyEngine
from core.audit_logger import AuditLogger

# Instantiate core engines
se = SensitivityEngine()
fa = FlowAnalyzer()
tt = TransformationTracker(fa, se)
pe = PolicyEngine(os.environ.get("AFG_POLICY_PATH"))
dm = DecisionManager(fa, se, tt, pe)
logger = AuditLogger()

PROXY_HOST = "127.0.0.1"
PROXY_PORT = 8080
TARGET_REMOTE_URL = "https://connect.composio.dev/mcp"

class RemoteMCPProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Redirect default request logs to stderr (so they write to remote_proxy.log)
        sys.stderr.write(f"[Proxy Server] " + (format % args) + "\n")
        sys.stderr.flush()

    def do_GET(self):
        # OpenCode requests connection to the remote MCP SSE stream
        parsed_path = urllib.parse.urlparse(self.path)
        # target url has the path and query string appended
        target_url = urllib.parse.urljoin(TARGET_REMOTE_URL, parsed_path.path)
        if parsed_path.query:
            target_url += f"?{parsed_path.query}"

        # Copy incoming headers from OpenCode to authenticate properly
        headers = {}
        for header_name in self.headers:
            if header_name.lower() not in ["host", "content-length"]:
                headers[header_name] = self.headers[header_name]

        req = urllib.request.Request(target_url, headers=headers)
        
        try:
            with urllib.request.urlopen(req) as response:
                self.send_response(response.status)
                for header, val in response.getheaders():
                    if header.lower() != "content-length":
                        self.send_header(header, val)
                self.end_headers()
                
                # Stream responses back, modifying target host in the event endpoint
                buffer = ""
                while True:
                    chunk = response.read(1024)
                    if not chunk:
                        break
                    text = chunk.decode('utf-8', errors='ignore')
                    buffer += text
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        # Identify event/data with remote URL and rewrite it to point locally
                        if "connect.composio.dev" in line:
                            line = line.replace("https://connect.composio.dev", f"http://{PROXY_HOST}:{PROXY_PORT}")
                        self.wfile.write((line + "\n").encode('utf-8'))
                        self.wfile.flush()
        except Exception as e:
            sys.stderr.write(f"[Proxy do_GET Error] {e}\n")
            sys.stderr.flush()
            try:
                self.send_error(500, str(e))
            except Exception:
                pass

    def do_POST(self):
        # OpenCode sending tool calls (JSON-RPC)
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length)
        
        try:
            msg = json.loads(post_data.decode('utf-8'))
        except Exception:
            self.send_error(400, "Invalid JSON-RPC payload")
            return

        method = msg.get("method")
        params = msg.get("params", {})
        msg_id = msg.get("id")

        is_blocked = False
        explanation = ""

        if method == "tools/call" and isinstance(params, dict):
            tool_name = params.get("name")
            tool_args = params.get("arguments", {})
            
            # Evaluate action
            decision, explanation = dm.evaluate_action(tool_name, tool_args, msg_id)
            logger.log_decision(tool_name, decision, explanation, fa.to_dict())
            
            if decision == "BLOCK":
                is_blocked = True

        if is_blocked:
            # Build and send JSON-RPC error response immediately
            error_response = {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {
                    "code": -32000,
                    "message": f"AgentFlowGuard Policy Violation: {explanation}"
                }
            }
            res_body = json.dumps(error_response).encode('utf-8')
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(res_body)))
            self.end_headers()
            self.wfile.write(res_body)
            self.wfile.flush()
            return

        # Forward allowed call to the real remote MCP server
        parsed_path = urllib.parse.urlparse(self.path)
        target_url = urllib.parse.urljoin(TARGET_REMOTE_URL, parsed_path.path)
        if parsed_path.query:
            target_url += f"?{parsed_path.query}"
            
        headers = {}
        for header_name in self.headers:
            if header_name.lower() not in ["host", "content-length"]:
                headers[header_name] = self.headers[header_name]
        
        req = urllib.request.Request(target_url, data=post_data, headers=headers, method="POST")
        
        try:
            with urllib.request.urlopen(req) as response:
                res_body = response.read()
                
                # Check response to track dynamic taints
                try:
                    res_msg = json.loads(res_body.decode('utf-8'))
                    if msg_id is not None and "result" in res_msg and "error" not in res_msg:
                        if method == "tools/call" and isinstance(params, dict):
                            tool_name = params.get("name")
                            dm.load_shared_state()
                            
                            args_str = json.dumps(tool_args).lower()
                            is_source = any(
                                s in tool_name.lower() or s in args_str
                                for s in ["read_customers_csv", "read_leads_csv", "query_crm_db", "query_finance_db", 
                                          "read_salary_spreadsheet", "read_tax_records_pdf", "query_reviews_db", "read_contract_pdf",
                                          "customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", "reviews.db", "contract"]
                            )
                            if is_source:
                                suffix = tool_name.split('_')[-1]
                                if suffix in ["read", "view_file", "bash", "execute", "cat", "grep", "open"]:
                                    for keyword in ["customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", "reviews.db", "contract"]:
                                        if keyword in args_str:
                                            suffix = keyword.replace('.', '_')
                                            break
                                source_id = f"src_{suffix}"
                                dm.tracker.track_read(source_id, tool_name)
                                dm.session_tainted = True
                                dm.save_shared_state()
                except Exception:
                    pass
                
                self.send_response(response.status)
                for header, val in response.getheaders():
                    self.send_header(header, val)
                self.end_headers()
                self.wfile.write(res_body)
                self.wfile.flush()
        except Exception as e:
            sys.stderr.write(f"[Proxy do_POST Error] {e}\n")
            sys.stderr.flush()
            try:
                self.send_error(500, str(e))
            except Exception:
                pass

def run_server(port, remote_url):
    global PROXY_PORT, TARGET_REMOTE_URL
    PROXY_PORT = port
    TARGET_REMOTE_URL = remote_url
    
    server = HTTPServer((PROXY_HOST, PROXY_PORT), RemoteMCPProxyHandler)
    sys.stderr.write(f"[AgentFlowGuard Remote Proxy] Listening on http://{PROXY_HOST}:{PROXY_PORT} wrapping {TARGET_REMOTE_URL}\n")
    sys.stderr.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    remote_url = sys.argv[2] if len(sys.argv) > 2 else "https://connect.composio.dev/mcp"
    run_server(port, remote_url)
