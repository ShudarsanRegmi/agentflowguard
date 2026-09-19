# session_state.py
import json
import os
import threading

STATE_FILE_PATH = "/home/aparichit/Projects/AgentFlowGuard/session_state.json"
lock = threading.Lock()

def initialize_session():
    """Reset the session state file with a clean slate at the beginning of a run."""
    with lock:
        initial_state = {
            "session_tainted": False,
            "nodes": [
                {"id": "agent_memory", "type": "memory", "label": "Agent Prompt Memory", "sensitivity": "PUBLIC"}
            ],
            "edges": [],
            "lineage": {}
        }
        with open(STATE_FILE_PATH, 'w') as f:
            json.dump(initial_state, f, indent=2)

def load_session():
    """Load the shared session state dynamically."""
    with lock:
        if not os.path.exists(STATE_FILE_PATH):
            return {
                "session_tainted": False,
                "nodes": [{"id": "agent_memory", "type": "memory", "label": "Agent Prompt Memory", "sensitivity": "PUBLIC"}],
                "edges": [],
                "lineage": {}
            }
        try:
            with open(STATE_FILE_PATH, 'r') as f:
                return json.load(f)
        except Exception:
            return {
                "session_tainted": False,
                "nodes": [{"id": "agent_memory", "type": "memory", "label": "Agent Prompt Memory", "sensitivity": "PUBLIC"}],
                "edges": [],
                "lineage": {}
            }

def save_session(state):
    """Write the updated session state to the shared file."""
    with lock:
        try:
            with open(STATE_FILE_PATH, 'w') as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass
