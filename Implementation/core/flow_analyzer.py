# flow_analyzer.py
import time
import json

class FlowNode:
    def __init__(self, node_id, node_type, label, sensitivity):
        self.id = node_id
        self.type = node_type # 'source', 'processing', 'sink', 'memory'
        self.label = label
        self.sensitivity = sensitivity

    def to_dict(self):
        return {
            "id": self.id,
            "type": self.type,
            "label": self.label,
            "sensitivity": self.sensitivity
        }

class FlowEdge:
    def __init__(self, source_id, target_id, action):
        self.source = source_id
        self.target = target_id
        self.action = action # 'READ', 'WRITE', 'APPEND', 'TRANSMIT'
        self.timestamp = time.strftime("%Y-%m-%dT%H:%M:%S")

    def to_dict(self):
        return {
            "source": self.source,
            "target": self.target,
            "action": self.action,
            "timestamp": self.timestamp
        }

class FlowAnalyzer:
    """
    Flow Analyzer:
    Constructs and manages the information-flow graph (DAG).
    Tracks relationships between tool outputs and subsequent tool inputs.
    """
    def __init__(self):
        self.nodes = {}
        self.edges = []
        self.pending_requests = {}
        
        # Initialize memory node as a central state tracker
        self.add_node("agent_memory", "memory", "Agent Prompt Memory", "PUBLIC")

    def load_state(self, state_data):
        self.nodes = {}
        for n in state_data.get("nodes", []):
            self.add_node(n["id"], n["type"], n["label"], n["sensitivity"])
        self.edges = []
        for e in state_data.get("edges", []):
            self.add_edge(e["source"], e["target"], e["action"])

    def add_node(self, node_id, node_type, label, sensitivity):
        if node_id not in self.nodes:
            self.nodes[node_id] = FlowNode(node_id, node_type, label, sensitivity)
        else:
            # Update sensitivity if higher classification is read
            from .sensitivity_engine import SensitivityLevel
            levels = [self.nodes[node_id].sensitivity, sensitivity]
            from .sensitivity_engine import SensitivityEngine
            se = SensitivityEngine()
            self.nodes[node_id].sensitivity = se.get_highest_sensitivity(levels)
        return self.nodes[node_id]

    def add_edge(self, source_id, target_id, action):
        edge = FlowEdge(source_id, target_id, action)
        self.edges.append(edge)
        return edge

    def get_source_to_sink_paths(self):
        """Traces and returns list of paths from source nodes to sink nodes."""
        paths = []
        sources = [n for n in self.nodes.values() if n.type == 'source']
        sinks = [n for n in self.nodes.values() if n.type == 'sink']
        
        # Build adjacency list
        adj = {n_id: [] for n_id in self.nodes}
        for e in self.edges:
            adj[e.source].append(e.target)
            
        def dfs(curr, target, path, visited):
            if curr == target:
                paths.append(list(path))
                return
            visited.add(curr)
            for neighbor in adj.get(curr, []):
                if neighbor not in visited:
                    path.append(neighbor)
                    dfs(neighbor, target, path, visited)
                    path.pop()
            visited.remove(curr)

        for src in sources:
            for snk in sinks:
                dfs(src.id, snk.id, [src.id], set())
                
        return paths

    def to_dict(self):
        return {
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges]
        }

    def to_mermaid(self):
        """Generates a Mermaid string representation of the flow graph."""
        lines = ["graph TD"]
        color_maps = {
            "PUBLIC": "fill:#f1f5f9,stroke:#cbd5e1",
            "INTERNAL": "fill:#e0f2fe,stroke:#3b82f6",
            "SENSITIVE": "fill:#fef3c7,stroke:#f59e0b",
            "RESTRICTED": "fill:#fee2e2,stroke:#ef4444"
        }
        
        for n in self.nodes.values():
            style = color_maps.get(n.sensitivity, color_maps["PUBLIC"])
            lines.append(f"    {n.id}[\"{n.label} <br/> ({n.sensitivity})\"]")
            lines.append(f"    style {n.id} {style}")
            
        for e in self.edges:
            lines.append(f"    {e.source} -->|{e.action}| {e.target}")
            
        return "\n".join(lines)
