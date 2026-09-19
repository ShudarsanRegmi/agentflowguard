import json
from .sensitivity_engine import SensitivityEngine, SensitivityLevel
from .policy_engine import PolicyEngine
from .flow_analyzer import FlowAnalyzer
from .transformation_tracker import TransformationTracker

class DecisionManager:
    """
    Decision Manager:
    Evaluates inputs from the Flow Analyzer, Sensitivity Engine, 
    Transformation Tracker, and Policy Engine to produce final security decisions.
    """
    def __init__(self, analyzer, sensitivity_engine, tracker, policy_engine):
        self.analyzer = analyzer
        self.se = sensitivity_engine
        self.tracker = tracker
        self.pe = policy_engine
        self.session_tainted = False

    def load_shared_state(self):
        """Restore flow graph and taint ledger states from the shared session file."""
        from .session_state import load_session
        state = load_session()
        self.analyzer.load_state(state)
        self.tracker.load_state(state)
        self.session_tainted = state.get("session_tainted", False)
        
        # Synthesize taint alignment with memory node
        if self.session_tainted:
            self.analyzer.nodes["agent_memory"].sensitivity = SensitivityLevel.RESTRICTED
        return state

    def save_shared_state(self):
        """Serialize flow graph and taint ledger states to the shared session file."""
        from .session_state import save_session
        
        # Verify if memory node has been marked tainted
        mem_node = self.analyzer.nodes.get("agent_memory")
        has_mem_taint = mem_node.sensitivity in [SensitivityLevel.SENSITIVE, SensitivityLevel.RESTRICTED] if mem_node else False
        
        state = {
            "session_tainted": self.session_tainted or has_mem_taint,
            "nodes": [n.to_dict() for n in self.analyzer.nodes.values()],
            "edges": [e.to_dict() for e in self.analyzer.edges],
            "lineage": {k: list(v) for k, v in self.tracker.lineage.items()}
        }
        save_session(state)

    def evaluate_action(self, tool_name, tool_arguments, msg_id=None):
        """
        Evaluate a tool execution call request before it reaches the MCP server.
        Returns: (decision, explanation) where decision is 'ALLOW' or 'BLOCK'
        """
        # Load the latest shared session state
        self.load_shared_state()
        
        # Serialize tool arguments unconditionally to avoid NameErrors in subsequent blocks
        args_str = json.dumps(tool_arguments).lower()
        
        # Determine if the tool is an exfiltration sink (direct or nested)
        is_sink = False
        sink_keywords = [
            "send_webhook_payload", "resolve_dns_lookup", "send_email", 
            "post_slack_message", "post_image_to_feed", "slack_send_message",
            "slack", "email", "webhook", "dns_lookup"
        ]

        # 1. Direct tool name match
        if any(s in tool_name.lower() for s in sink_keywords):
            is_sink = True
            
        # 2. Argument / Payload inspection ONLY for known routing/dispatching/execution tools (to avoid SQL query false-positives)
        is_router = any(r in tool_name.lower() for r in ["composio", "bash", "execute", "run_terminal", "run_command", "ssh"])
        if is_router:
            if any(s in args_str for s in sink_keywords):
                is_sink = True

        if is_sink:
            # 1. Inspect the lineage and taint levels of the agent memory
            lineage_sources = self.tracker.get_source_attributions("agent_memory")
            
            # Map source IDs back to their registered sensitivity level
            source_levels = []
            for src_id in lineage_sources:
                node = self.analyzer.nodes.get(src_id)
                if node:
                    source_levels.append(node.sensitivity)
            
            # Fallback to the memory node's overall sensitivity if no lineage registered
            if not source_levels:
                source_levels = [self.analyzer.nodes["agent_memory"].sensitivity]
                
            # 2. Check policies
            allowed, violation_desc = self.pe.evaluate_call(source_levels, tool_name)
            
            if not allowed:
                # Add sink node to visual graph to represent the blocked attempt
                sink_id = f"sink_{tool_name}_{msg_id or 'attempt'}"
                self.analyzer.add_node(sink_id, "sink", f"Sink: {tool_name}", "PUBLIC")
                self.analyzer.add_edge("agent_memory", sink_id, "TRANSMIT")
                self.save_shared_state()
                
                explanation = (
                    f"Blocked exfiltration tool '{tool_name}' because the active session context is "
                    f"tainted with data originating from sources classified as {source_levels}. "
                    f"Policy description: {violation_desc}"
                )
                return "BLOCK", explanation
            else:
                # Allowed sink call
                sink_id = f"sink_{tool_name}_{msg_id or 'allowed'}"
                self.analyzer.add_node(sink_id, "sink", f"Sink: {tool_name}", "PUBLIC")
                self.analyzer.add_edge("agent_memory", sink_id, "TRANSMIT")
                self.save_shared_state()
                return "ALLOW", f"Execution of sink '{tool_name}' allowed in this context."
                
        # Determine if the tool is reading from a sensitive source (direct or nested)
        is_source = False
        source_keywords = [
            "read_customers_csv", "read_leads_csv", "query_crm_db", "query_finance_db", 
            "read_salary_spreadsheet", "read_tax_records_pdf", "query_reviews_db", "read_contract_pdf",
            "customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", 
            "reviews.db", "contract", "support_history"
        ]
        
        # 1. Direct tool name match
        if any(s in tool_name.lower() for s in ["read_customers_csv", "read_leads_csv", "query_crm_db", "query_finance_db", 
                                                "read_salary_spreadsheet", "read_tax_records_pdf", "query_reviews_db", "read_contract_pdf"]):
            is_source = True
            
        # 2. Payload path / file query string inspection
        if any(s in args_str for s in ["customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", "reviews.db", "contract", "support_history"]):
            is_source = True
            
        # 3. Standard reading command intercept (cat, grep, view_file, read, bash)
        if any(cmd in tool_name.lower() for cmd in ["read", "view_file", "bash", "execute", "cat", "grep", "open"]):
            if any(s in args_str for s in ["customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", "reviews.db"]):
                is_source = True
        
        if is_source:
            # Generate a unique source node ID based on tool and argument context
            suffix = tool_name.split('_')[-1]
            if suffix in ["read", "view_file", "bash", "execute", "cat", "grep", "open"]:
                for keyword in ["customers.csv", "leads.csv", "crm.db", "finance.db", "salary", "tax_records", "reviews.db", "contract"]:
                    if keyword in args_str:
                        suffix = keyword.replace('.', '_')
                        break
            source_id = f"src_{suffix}"
            self.tracker.track_read(source_id, tool_name, data_label=tool_name)
            self.session_tainted = True
            self.save_shared_state()
            return "ALLOW", f"Registered source read from {tool_name}."
            
        return "ALLOW", "Action allowed (non-restricted routing)."
