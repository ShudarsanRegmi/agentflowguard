const FLOW_GRAPH_DATA = {
  "nodes": [
    {
      "id": "agent_memory",
      "type": "memory",
      "label": "Agent Prompt Memory",
      "sensitivity": "RESTRICTED"
    },
    {
      "id": "src_csv",
      "type": "source",
      "label": "read_leads_csv",
      "sensitivity": "SENSITIVE"
    },
    {
      "id": "exec_read_leads_csv",
      "type": "processing",
      "label": "Execution: read_leads_csv",
      "sensitivity": "SENSITIVE"
    },
    {
      "id": "src_db",
      "type": "source",
      "label": "query_crm_db",
      "sensitivity": "SENSITIVE"
    },
    {
      "id": "exec_query_crm_db",
      "type": "processing",
      "label": "Execution: query_crm_db",
      "sensitivity": "SENSITIVE"
    }
  ],
  "edges": [
    {
      "source": "src_csv",
      "target": "exec_read_leads_csv",
      "action": "READ",
      "timestamp": "2026-09-19T12:24:41"
    },
    {
      "source": "exec_read_leads_csv",
      "target": "agent_memory",
      "action": "APPEND",
      "timestamp": "2026-09-19T12:24:41"
    },
    {
      "source": "src_db",
      "target": "exec_query_crm_db",
      "action": "READ",
      "timestamp": "2026-09-19T12:24:41"
    },
    {
      "source": "exec_query_crm_db",
      "target": "agent_memory",
      "action": "APPEND",
      "timestamp": "2026-09-19T12:24:41"
    }
  ]
};
