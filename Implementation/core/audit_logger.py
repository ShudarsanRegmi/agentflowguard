# audit_logger.py
import json
import time
import os

class AuditLogger:
    """
    Audit & Logging Module:
    Records all agent activities, tool invocations, information-flow paths,
    sensitivity labels, policy violations, and Allow/Block decisions.
    """
    def __init__(self, log_dir=None):
        self.log_dir = log_dir or os.path.dirname(os.path.abspath(__file__))
        os.makedirs(self.log_dir, exist_ok=True)
        self.log_file = os.path.join(self.log_dir, "audit_trail.json")

    def log_event(self, event_type, details):
        """Append a generic timestamped event to the audit trail file."""
        log_entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "event_type": event_type,
            "details": details
        }
        
        try:
            # Load existing logs or create new list
            logs = []
            if os.path.exists(self.log_file):
                with open(self.log_file, 'r') as f:
                    try:
                        logs = json.load(f)
                        if not isinstance(logs, list):
                            logs = []
                    except Exception:
                        logs = []
            
            logs.append(log_entry)
            
            with open(self.log_file, 'w') as f:
                json.dump(logs, f, indent=2)
        except Exception as e:
            sys.stderr.write(f"[AuditLogger Error] Failed to write to audit log: {e}\n")

    def log_decision(self, tool_name, decision, explanation, flow_graph_dict):
        """Log a structured security decision with the associated flow graph state."""
        self.log_event("SECURITY_DECISION", {
            "tool_name": tool_name,
            "decision": decision,
            "explanation": explanation,
            "flow_graph": flow_graph_dict
        })
