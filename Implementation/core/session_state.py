"""
session_state.py: Unified Session State helper using SessionStore.
"""

import os
from .session_store import SessionStore

def get_session_store(session_id: str = None) -> SessionStore:
    return SessionStore(session_id)

def initialize_session(session_id: str = None):
    """Reset the session state store with a clean slate."""
    store = SessionStore(session_id)
    store.reset_session()

def load_session(session_id: str = None) -> dict:
    """Load the shared session state dynamically via SessionStore."""
    store = SessionStore(session_id)
    return store.get_state()

def save_session(state: dict, session_id: str = None):
    """Write the updated session state to the shared file via SessionStore."""
    store = SessionStore(session_id)
    store._write_state(state)
