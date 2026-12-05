"""
session_state.py: Unified Session State helper using SessionStore.
"""

import os
from .session_store import SessionStore

def get_session_store(session_id: str = None) -> SessionStore:
    return SessionStore(session_id)

def initialize_session(session_id: str = None):
    """Reset the session state store with a clean slate at the start of every AFG run.
    
    This unconditionally writes a clean default state — NOT relying on _ensure_initialized()
    which only initializes if the file is missing. Without this, stale taint from a previous
    run persists on disk and blocks all sinks in the next session.
    """
    store = SessionStore(session_id)
    # Unconditionally reset — _ensure_initialized only runs if file doesn't exist,
    # but the file always exists from previous runs, so we must explicitly reset.
    store.reset_session()

def load_session(session_id: str = None) -> dict:
    """Load the shared session state dynamically via SessionStore."""
    store = SessionStore(session_id)
    return store.get_state()

def save_session(state: dict, session_id: str = None):
    """Write the updated session state to the shared file via SessionStore."""
    store = SessionStore(session_id)
    store._write_state(state)
