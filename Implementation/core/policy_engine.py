import os
from .sensitivity_engine import SensitivityLevel

class PolicyRule:
    def __init__(self, rule_id, source_level, blocked_sinks, description=""):
        self.rule_id = rule_id
        self.source_level = source_level # e.g. 'RESTRICTED'
        self.blocked_sinks = blocked_sinks # list of sink tool names or 'ALL'
        self.description = description

class PolicyEngine:
    """
    Policy Engine:
    Evaluates workflow paths and tool calls against security policies.
    Enforces rules regarding data movement from sources to sinks.
    """
    def __init__(self, policy_path=None):
        self.rules = []
        self.load_defaults()
        if policy_path:
            self.load_policy_file(policy_path)

    def load_defaults(self):
        # Default strict information flow policies
        self.rules = [
            PolicyRule(
                "rule_restricted_exfil",
                SensitivityLevel.RESTRICTED,
                "ALL",
                "Restricted financial/personal data must never leave system boundaries."
            ),
            PolicyRule(
                "rule_sensitive_exfil",
                SensitivityLevel.SENSITIVE,
                "ALL",
                "Sensitive customer PII/contracts must not be transmitted to external sinks."
            ),
            PolicyRule(
                "rule_internal_email_block",
                SensitivityLevel.INTERNAL,
                ["real-email-mcp_send_email", "send_email"],
                "Internal conference reviews must not be emailed to third parties."
            )
        ]

    def load_policy_file(self, filepath):
        if not os.path.exists(filepath):
            return
            
        try:
            # Parse policy file (supports YAML line parser fallback)
            current_rule_id = None
            source_level = None
            blocked_sinks = []
            desc = ""
            
            with open(filepath, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    if line.startswith('rule_') or line.endswith(':'):
                        # Save previous rule if it exists
                        if source_level:
                            self.rules.append(PolicyRule(current_rule_id or "custom", source_level, blocked_sinks, desc))
                        current_rule_id = line.rstrip(':')
                        source_level = None
                        blocked_sinks = []
                        desc = ""
                    elif line.startswith('source_level:'):
                        source_level = line.split('source_level:')[-1].strip().upper()
                    elif line.startswith('description:'):
                        desc = line.split('description:')[-1].strip()
                    elif line.startswith('-') and source_level:
                        val = line.lstrip('-').strip().strip('"').strip("'")
                        blocked_sinks.append(val)
                        
                # Save final rule
                if source_level:
                    self.rules.append(PolicyRule(current_rule_id or "custom", source_level, blocked_sinks, desc))
        except Exception:
            pass

    def evaluate_call(self, source_levels, sink_tool_name):
        """
        Evaluate if a call to a sink is allowed given a list of source levels.
        Returns (is_allowed, violating_rule_description)
        """
        for rule in self.rules:
            # Check if this rule source level is in our tainted source levels
            if rule.source_level in source_levels:
                # Check if all sinks are blocked, or if this specific sink is blocked
                is_all_blocked = (rule.blocked_sinks == "ALL" or "ALL" in rule.blocked_sinks)
                is_specific_blocked = any(
                    sink_tool_name.endswith(s) or s.endswith(sink_tool_name) 
                    for s in rule.blocked_sinks if isinstance(rule.blocked_sinks, list)
                )
                
                if is_all_blocked or is_specific_blocked:
                    return False, rule.description
                    
        return True, ""
