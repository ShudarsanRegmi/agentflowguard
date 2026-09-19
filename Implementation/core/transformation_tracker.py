from .sensitivity_engine import SensitivityEngine, SensitivityLevel

class TransformationTracker:
    """
    Transformation Tracker:
    Tracks data changes across tool invocations and propagates sensitivity labels.
    Maintains data lineage and preserves source attribution across derived outputs.
    """
    def __init__(self, flow_analyzer, sensitivity_engine):
        self.analyzer = flow_analyzer
        self.se = sensitivity_engine
        self.lineage = {}  # target_node_id -> set(original_source_node_ids)

    def load_state(self, state_data):
        self.lineage = {}
        for k, v in state_data.get("lineage", {}).items():
            self.lineage[k] = set(v)

    def to_dict(self):
        return {
            "lineage": {k: list(v) for k, v in self.lineage.items()}
        }

    def track_read(self, source_id, tool_name, data_label=None):
        """Record reading from a source into a tool execution context."""
        sensitivity = self.se.get_tool_sensitivity(tool_name)
        
        # Add source node to flow analyzer
        self.analyzer.add_node(source_id, "source", data_label or source_id, sensitivity)
        # Add execution node
        exec_id = f"exec_{tool_name}"
        self.analyzer.add_node(exec_id, "processing", f"Execution: {tool_name}", sensitivity)
        
        # Establish edges
        self.analyzer.add_edge(source_id, exec_id, "READ")
        self.analyzer.add_edge(exec_id, "agent_memory", "APPEND")
        
        # Maintain lineage data
        if exec_id not in self.lineage:
            self.lineage[exec_id] = set()
        self.lineage[exec_id].add(source_id)
        
        if "agent_memory" not in self.lineage:
            self.lineage["agent_memory"] = set()
        self.lineage["agent_memory"].add(source_id)
        
        # Propagate sensitivity label to agent memory
        current_mem_level = self.analyzer.nodes["agent_memory"].sensitivity
        new_mem_level = self.se.get_highest_sensitivity([current_mem_level, sensitivity])
        self.analyzer.nodes["agent_memory"].sensitivity = new_mem_level

    def track_transformation(self, input_node_id, transform_tool_name, output_node_id):
        """Track data transformations (e.g. translation, summarizing, writing)."""
        sensitivity = self.analyzer.nodes.get(input_node_id, FlowNode("dummy", "memory", "dummy", "PUBLIC")).sensitivity
        
        # Add processing node
        exec_id = f"exec_{transform_tool_name}"
        self.analyzer.add_node(exec_id, "processing", f"Transformation: {transform_tool_name}", sensitivity)
        self.analyzer.add_node(output_node_id, "processing", output_node_id, sensitivity)
        
        # Build linkages
        self.analyzer.add_edge(input_node_id, exec_id, "READ")
        self.analyzer.add_edge(exec_id, output_node_id, "WRITE")
        
        # Track lineage
        input_sources = self.lineage.get(input_node_id, set())
        if exec_id not in self.lineage:
            self.lineage[exec_id] = set()
        self.lineage[exec_id].update(input_sources)
        
        if output_node_id not in self.lineage:
            self.lineage[output_node_id] = set()
        self.lineage[output_node_id].update(input_sources)

    def get_source_attributions(self, node_id):
        """Returns the set of original source nodes associated with a node's data lineage."""
        return list(self.lineage.get(node_id, set()))
