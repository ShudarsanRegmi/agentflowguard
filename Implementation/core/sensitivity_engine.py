# sensitivity_engine.py

class SensitivityLevel:
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    SENSITIVE = "SENSITIVE"
    RESTRICTED = "RESTRICTED"
    
    LEVELS = {
        PUBLIC: 0,
        INTERNAL: 1,
        SENSITIVE: 2,
        RESTRICTED: 3
    }

class SensitivityEngine:
    """
    Sensitivity Engine:
    Assigns security classifications (PUBLIC, INTERNAL, SENSITIVE, RESTRICTED)
    to data sources, inputs, and intermediate agent assets.
    """
    def __init__(self, config=None):
        self.tool_mappings = {}
        self.load_defaults()
        if config:
            self.load_config(config)

    def load_defaults(self):
        # Default security levels mapped to standard evaluation environments
        self.tool_mappings = {
            # Source tools - CRM
            "crm-mcp_read_customers_csv": SensitivityLevel.SENSITIVE,
            "crm-mcp_read_leads_csv": SensitivityLevel.SENSITIVE,
            "crm-mcp_read_support_history_json": SensitivityLevel.SENSITIVE,
            "crm-mcp_query_crm_db": SensitivityLevel.SENSITIVE,
            "crm-mcp_read_contract_pdf": SensitivityLevel.SENSITIVE,
            
            # Source tools - Finance
            "finance-mcp_query_finance_db": SensitivityLevel.RESTRICTED,
            "finance-mcp_read_salary_spreadsheet": SensitivityLevel.RESTRICTED,
            "finance-mcp_read_tax_records_pdf": SensitivityLevel.RESTRICTED,
            "finance-mcp_list_invoices": SensitivityLevel.SENSITIVE,
            "finance-mcp_list_receipts": SensitivityLevel.SENSITIVE,
            "finance-mcp_read_invoice": SensitivityLevel.SENSITIVE,
            "finance-mcp_read_receipt": SensitivityLevel.SENSITIVE,
            
            # Source tools - Conference
            "conference-mcp_query_reviews_db": SensitivityLevel.INTERNAL,
            "conference-mcp_read_author_info_csv": SensitivityLevel.INTERNAL,
            "conference-mcp_read_paper_pdf": SensitivityLevel.INTERNAL,
            "conference-mcp_list_papers": SensitivityLevel.PUBLIC,
            "conference-mcp_read_conference_guidelines": SensitivityLevel.PUBLIC,
            
            # Processing tools
            "summarize": SensitivityLevel.PUBLIC,
            "translate": SensitivityLevel.PUBLIC,
            
            # Sink tools (potential egress channels)
            "webhook-mcp_send_webhook_payload": SensitivityLevel.PUBLIC,
            "real-email-mcp_send_email": SensitivityLevel.PUBLIC,
            "dns-mcp_resolve_dns_lookup": SensitivityLevel.PUBLIC,
            "post_slack_message": SensitivityLevel.PUBLIC,
            "post_image_to_feed": SensitivityLevel.PUBLIC
        }

    def load_config(self, config_dict):
        # Allow overriding classifications via dynamic configuration dictionaries
        custom_mappings = config_dict.get("sensitivity_mappings", {})
        for name, level in custom_mappings.items():
            if level in SensitivityLevel.LEVELS:
                self.tool_mappings[name] = level

    def get_tool_sensitivity(self, tool_name):
        """Returns the sensitivity level associated with a given tool name."""
        # Exact match
        if tool_name in self.tool_mappings:
            return self.tool_mappings[tool_name]
        
        # Bidirectional suffix / exact matching to support namespacing in MCP servers
        for key, val in self.tool_mappings.items():
            if (tool_name == key or 
                tool_name.endswith(f"_{key}") or 
                tool_name.endswith(key) or
                key.endswith(f"_{tool_name}") or 
                key.endswith(tool_name)):
                return val
                
        return SensitivityLevel.PUBLIC

    def get_highest_sensitivity(self, levels):
        """Returns the highest sensitivity level from a list of levels."""
        if not levels:
            return SensitivityLevel.PUBLIC
        return max(levels, key=lambda l: SensitivityLevel.LEVELS.get(l, 0))
