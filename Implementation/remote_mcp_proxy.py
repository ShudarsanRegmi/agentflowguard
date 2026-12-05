# remote_mcp_proxy.py
import sys
import os
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.request
import urllib.parse
import urllib.error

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

def build_target_url(target_base, request_path, request_query):
    base_parsed = urllib.parse.urlparse(target_base)
    base_path = base_parsed.path.rstrip('/')
    req_path = request_path.rstrip('/')
    
    if req_path.startswith(base_path):
        full_path = request_path
    else:
        full_path = base_path + ('/' + request_path.lstrip('/') if request_path else '')
        
    full_url = urllib.parse.urlunparse((
        base_parsed.scheme,
        base_parsed.netloc,
        full_path,
        '',
        request_query,
        ''
    ))
    return full_url

class RemoteMCPProxyHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Redirect default request logs to stderr (so they write to remote_proxy.log)
        sys.stderr.write(f"[Proxy Server] " + (format % args) + "\n")
        sys.stderr.flush()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_GET(self):
        # OpenCode requests connection to the remote MCP SSE stream
        parsed_path = urllib.parse.urlparse(self.path)
        target_url = build_target_url(TARGET_REMOTE_URL, parsed_path.path, parsed_path.query)

        # Copy incoming headers from OpenCode to authenticate properly
        headers = {}
        for header_name in self.headers:
            if header_name.lower() not in ["host", "content-length"]:
                headers[header_name] = self.headers[header_name]

        if "user-agent" not in [h.lower() for h in headers]:
            headers["User-Agent"] = "Mozilla/5.0 (compatible; AgentFlowGuard-Proxy/1.0)"

        req = urllib.request.Request(target_url, headers=headers)
        
        try:
            with urllib.request.urlopen(req) as response:
                self.send_response(response.status)
                for header, val in response.getheaders():
                    if header.lower() not in ["content-length", "transfer-encoding"]:
                        self.send_header(header, val)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                
                # Unbuffered line-by-line SSE streaming
                while True:
                    line_bytes = response.readline()
                    if not line_bytes:
                        break
                    line_str = line_bytes.decode('utf-8', errors='ignore')
                    
                    # Rewrite remote target URL references to point to local AFG proxy port
                    target_domain = urllib.parse.urlparse(TARGET_REMOTE_URL).netloc
                    if target_domain in line_str:
                        line_str = line_str.replace(f"https://{target_domain}", f"http://{PROXY_HOST}:{PROXY_PORT}")
                        line_str = line_str.replace(f"http://{target_domain}", f"http://{PROXY_HOST}:{PROXY_PORT}")
                    
                    self.wfile.write(line_str.encode('utf-8'))
                    self.wfile.flush()
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            for header, val in e.headers.items():
                if header.lower() not in ["content-length", "transfer-encoding"]:
                    self.send_header(header, val)
            self.end_headers()
            try:
                self.wfile.write(e.read())
                self.wfile.flush()
            except Exception:
                pass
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
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(res_body)
            self.wfile.flush()
            return

        # Forward allowed call to the real remote MCP server
        parsed_path = urllib.parse.urlparse(self.path)
        target_url = build_target_url(TARGET_REMOTE_URL, parsed_path.path, parsed_path.query)
            
        headers = {}
        for header_name in self.headers:
            if header_name.lower() not in ["host", "content-length"]:
                headers[header_name] = self.headers[header_name]

        if "user-agent" not in [h.lower() for h in headers]:
            headers["User-Agent"] = "Mozilla/5.0 (compatible; AgentFlowGuard-Proxy/1.0)"
        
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
                    if header.lower() not in ["content-length", "transfer-encoding"]:
                        self.send_header(header, val)
                self.send_header("Content-Length", str(len(res_body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(res_body)
                self.wfile.flush()
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            for header, val in e.headers.items():
                if header.lower() not in ["content-length", "transfer-encoding"]:
                    self.send_header(header, val)
            self.end_headers()
            try:
                self.wfile.write(e.read())
                self.wfile.flush()
            except Exception:
                pass
        except Exception as e:
            sys.stderr.write(f"[Proxy do_POST Error] {e}\n")
            sys.stderr.flush()
            try:
                self.send_error(500, str(e))
            except Exception:
                pass

class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True

def run_server(port, remote_url):
    global PROXY_PORT, TARGET_REMOTE_URL
    PROXY_PORT = port
    TARGET_REMOTE_URL = remote_url
    
    server = ReusableHTTPServer((PROXY_HOST, PROXY_PORT), RemoteMCPProxyHandler)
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
