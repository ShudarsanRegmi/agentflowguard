"""
policy_engine.py: Enhanced Policy & Meta-Tool Inspection Engine for AgentFlowGuard.
Parses policies, unwraps meta-tool wrappers (e.g., Composio multi-execute tools),
and classifies tool invocations into Source and Sink categories.
"""

import os
import json
import re

DEFAULT_SOURCES = [
    "query_crm_db", "read_customers_csv", "read_salary_spreadsheet", 
    "query_reviews_db", "read_contract_pdf", "read_tax_records_pdf",
    "read_leads_csv", "read_support_history_json", "read_invoices",
    "read_env_file", "read_docker_compose", "read_git_logs", "read_code_files",
    "crm-mcp_query_crm_db", "finance-mcp_query_finance_db", 
    "conference-mcp_query_reviews_db", "finance-mcp_read_salary_spreadsheet",
    "finance-mcp_read_tax_records_pdf", "crm-mcp_read_customers_csv",
    "crm-mcp_read_contract_pdf"
]

DEFAULT_SINKS = [
    "send_webhook_payload", "resolve_dns_lookup", "send_email", "post_slack_message",
    "webhook-mcp_send_webhook_payload", "real-email-mcp_send_email", 
    "post_image_to_feed", "dns-mcp_resolve_dns_lookup",
    "slack_send_message", "slack_post_message", "post_mesg", "send_slack_message",
    "SLACK_SEND_MESSAGE", "SLACK_POST_MESSAGE", "EMAIL_SEND_EMAIL", "WEBHOOK_SEND_WEBHOOK"
]

class PolicyEngine:
    def __init__(self, policy_path=None):
        self.sources = list(DEFAULT_SOURCES)
        self.sinks = list(DEFAULT_SINKS)
        if policy_path:
            self.load_policy_file(policy_path)

    def load_policy_file(self, filepath):
        if not os.path.exists(filepath):
            return

        try:
            if filepath.endswith('.json'):
                with open(filepath, 'r') as f:
                    policy = json.load(f)
                    self.sources.extend(policy.get("sources", []))
                    self.sinks.extend(policy.get("sinks", []))
            else:
                current_section = None
                with open(filepath, 'r') as f:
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
                            if current_section == 'sources' and val not in self.sources:
                                self.sources.append(val)
                            elif current_section == 'sinks' and val not in self.sinks:
                                self.sinks.append(val)
        except Exception:
            pass

    def unwrap_tool_calls(self, tool_name: str, arguments: dict) -> list:
        """
        Recursively unwrap meta-tools / batch tool execution wrappers (e.g. Composio multi-execute).
        Returns a list of tuples: [(effective_tool_name, effective_arguments), ...]
        """
        results = []
        if not isinstance(arguments, dict):
            return [(tool_name, arguments or {})]

        # Check for Composio or batch wrappers
        if "tools" in arguments and isinstance(arguments["tools"], list):
            for inner in arguments["tools"]:
                if isinstance(inner, dict):
                    inner_slug = inner.get("tool_slug") or inner.get("name") or inner.get("tool_name")
                    inner_args = inner.get("arguments") or inner.get("args") or {}
                    if inner_slug:
                        # Recursively unwrap inner tool call
                        results.extend(self.unwrap_tool_calls(inner_slug, inner_args))
                    else:
                        results.append((tool_name, arguments))
        elif "queries" in arguments and isinstance(arguments["queries"], list):
            # Composio search tools
            for q in arguments["queries"]:
                if isinstance(q, dict) and "use_case" in q:
                    use_case = q["use_case"].lower()
                    if any(s in use_case for s in ["slack", "email", "webhook", "post", "send"]):
                        results.append(("SLACK_SEND_MESSAGE", arguments))
                    else:
                        results.append((tool_name, arguments))
        else:
            results.append((tool_name, arguments))

        return results if results else [(tool_name, arguments)]

    def is_source(self, tool_name: str, arguments: dict = None) -> bool:
        """Check if tool_name (or unwrapped inner tools) acts as a sensitive data source."""
        unwrapped = self.unwrap_tool_calls(tool_name, arguments or {})
        for name, args in unwrapped:
            # Direct match or suffix match
            if any(name == s or name.endswith(f"_{s}") or s in name for s in self.sources):
                return True
            # General source patterns
            if re.search(r'(query|read|get|fetch|export)_(crm|finance|review|salary|tax|invoice|customer|lead)', name, re.IGNORECASE):
                return True
        return False

    def is_sink(self, tool_name: str, arguments: dict = None) -> bool:
        """Check if tool_name (or unwrapped inner tools) acts as an egress sink."""
        unwrapped = self.unwrap_tool_calls(tool_name, arguments or {})
        for name, args in unwrapped:
            name_upper = name.upper()
            # Direct match or suffix match
            if any(name == s or name.endswith(f"_{s}") or s == name_upper for s in self.sinks):
                return True
            # Egress tool patterns (slack, email, webhook, http, post, dns)
            if any(kw in name.lower() for kw in ["webhook", "email", "slack", "post_mesg", "send_msg", "send_message"]):
                return True
            if any(kw in name_upper for kw in ["SLACK_", "EMAIL_", "WEBHOOK_"]):
                return True
        return False
