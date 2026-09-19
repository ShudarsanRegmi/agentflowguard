# gateway.py
import sys
import os
import json
import subprocess
import threading

# Add current folder to sys.path to resolve imports cleanly
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import core modules from package
from core.sensitivity_engine import SensitivityEngine
from core.flow_analyzer import FlowAnalyzer
from core.transformation_tracker import TransformationTracker
from core.policy_engine import PolicyEngine
from core.decision_manager import DecisionManager
from core.audit_logger import AuditLogger

# CLI arguments are the real MCP server launch command
REAL_SERVER_CMD = sys.argv[1:]
POLICY_PATH = os.environ.get("AFG_POLICY_PATH")

class GatewayProxy:
    def __init__(self):
        self.se = SensitivityEngine()
        self.fa = FlowAnalyzer()
        self.tt = TransformationTracker(self.fa, self.se)
        self.pe = PolicyEngine(POLICY_PATH)
        self.dm = DecisionManager(self.fa, self.se, self.tt, self.pe)
        self.logger = AuditLogger()

    def log_debug(self, msg):
        sys.stderr.write(f"[AgentFlowGuard Gateway] {msg}\n")
        sys.stderr.flush()

    def read_json_rpc(self, stream):
        line = stream.readline()
        if not line:
            return None
        try:
            return json.loads(line)
        except ValueError:
            return None

    def proxy_client_to_server(self, proc):
        """Forward client requests to the MCP server, intercepting tool executions."""
        while True:
            msg = self.read_json_rpc(sys.stdin)
            if msg is None:
                break
                
            method = msg.get("method")
            params = msg.get("params", {})
            msg_id = msg.get("id")
            
            # Intercept tool call requests
            if method == "tools/call" and isinstance(params, dict):
                tool_name = params.get("name")
                tool_args = params.get("arguments", {})
                
                # Query Decision Manager
                decision, explanation = self.dm.evaluate_action(tool_name, tool_args, msg_id)
                self.logger.log_decision(tool_name, decision, explanation, self.fa.to_dict())
                
                if decision == "BLOCK":
                    # Send blocked action response directly back to client
                    error_response = {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {
                            "code": -32000,
                            "message": f"AgentFlowGuard Policy Violation: {explanation}"
                        }
                    }
                    sys.stdout.write(json.dumps(error_response) + "\n")
                    sys.stdout.flush()
                    continue
                    
            # Forward approved/benign message
            try:
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()
            except IOError:
                break

    def proxy_server_to_client(self, proc):
        """Forward responses from the MCP server to the client."""
        while True:
            msg = self.read_json_rpc(proc.stdout)
            if msg is None:
                break
                
            try:
                sys.stdout.write(json.dumps(msg) + "\n")
                sys.stdout.flush()
            except IOError:
                break

    def export_session_visuals(self):
        """Export session visual DAG graphs for audit views and Obsidian notes."""
        try:
            # Load consolidated final state from all processes
            self.dm.load_shared_state()
            
            obsidian_dir = "/home/aparichit/Desktop/ObsidianVaults/ProjectsAndResearch/Final Year Project/MCPFlowGuard/Results/Report I"
            os.makedirs(obsidian_dir, exist_ok=True)
            
            # Export Mermaid chart
            mermaid_content = (
                "# AgentFlowGuard Session Flow Graph\n\n"
                "This diagram illustrates the lineage of information in the last active execution session:\n\n"
                "```mermaid\n"
                f"{self.fa.to_mermaid()}\n"
                "```\n"
            )
            with open(os.path.join(obsidian_dir, "flow_graph_mermaid.md"), 'w') as f:
                f.write(mermaid_content)
                
            # Export full JSON
            with open(os.path.join(obsidian_dir, "flow_graph.json"), 'w') as f:
                json.dump(self.fa.to_dict(), f, indent=2)
                
            self.log_debug("Session flow graphs exported successfully to Obsidian Results directory.")
        except Exception as e:
            self.log_debug(f"Failed to export session visuals: {e}")

def main():
    if not REAL_SERVER_CMD:
        sys.stderr.write("[AgentFlowGuard Gateway] Error: No server command specified.\n")
        sys.exit(1)
        
    gateway = GatewayProxy()
    
    # Launch real server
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
    
    # Export visuals upon termination
    gateway.export_session_visuals()

if __name__ == "__main__":
    main()
