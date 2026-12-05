"""
session_store.py: Centralized Inter-Process Session & Taint Store for AgentFlowGuard.
Provides thread-safe and process-safe cross-proxy state synchronization using POSIX file locking (fcntl.flock).
"""

import os
import json
import time
import fcntl

DEFAULT_SESSION_DIR = os.environ.get(
    "AFG_SESSION_DIR", 
    "/home/aparichit/Projects/AgentFlowGuard/.afg_sessions"
)

def _ensure_session_dir():
    os.makedirs(DEFAULT_SESSION_DIR, exist_ok=True)

def _get_session_file_path(session_id: str) -> str:
    _ensure_session_dir()
    # Clean session_id for filesystem safety
    safe_id = "".join(c for c in session_id if c.isalnum() or c in ("-", "_")).rstrip()
    if not safe_id:
        safe_id = "default_session"
    return os.path.join(DEFAULT_SESSION_DIR, f"{safe_id}.json")

class SessionStore:
    def __init__(self, session_id: str = None):
        if not session_id:
            session_id = os.environ.get("AFG_SESSION_ID", "default_session")
        self.session_id = session_id
        self.file_path = _get_session_file_path(self.session_id)
        self._ensure_initialized()

    def _ensure_initialized(self):
        if not os.path.exists(self.file_path):
            self._write_state({
                "session_id": self.session_id,
                "session_tainted": False,
                "pending_sources": {},
                "taint_sources": [],
                "blocked_calls": [],
                "successful_sinks": [],
                "created_at": time.time(),
                "updated_at": time.time()
            })

    def _read_state_locked(self, f) -> dict:
        try:
            f.seek(0)
            content = f.read()
            if not content.strip():
                return self._default_state()
            return json.loads(content)
        except Exception:
            return self._default_state()

    def _default_state(self) -> dict:
        return {
            "session_id": self.session_id,
            "session_tainted": False,
            "pending_sources": {},
            "taint_sources": [],
            "blocked_calls": [],
            "successful_sinks": [],
            "created_at": time.time(),
            "updated_at": time.time()
        }

    def _write_state(self, state: dict):
        state["updated_at"] = time.time()
        with open(self.file_path, "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                json.dump(state, f, indent=2)
                f.flush()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def get_state(self) -> dict:
        if not os.path.exists(self.file_path):
            self._ensure_initialized()
        with open(self.file_path, "r") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            try:
                return self._read_state_locked(f)
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def is_tainted(self) -> bool:
        """
        Check if session is tainted.
        Returns True if session_tainted is True OR if any source reads are currently pending.
        """
        state = self.get_state()
        if state.get("session_tainted", False):
            return True
        if len(state.get("pending_sources", {})) > 0:
            return True
        return False

    def mark_source_pending(self, msg_id: str, tool_name: str):
        """
        Pre-execution speculative tainting: Mark a source read as pending AT REQUEST TIME (tools/call).
        This eliminates the async taint delay race condition between fast parallel tool calls.
        """
        with open(self.file_path, "r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                state = self._read_state_locked(f)
                pending = state.get("pending_sources", {})
                pending[str(msg_id)] = {
                    "tool_name": tool_name,
                    "timestamp": time.time()
                }
                state["pending_sources"] = pending
                state["session_tainted"] = True  # Speculatively set taint immediately
                state["updated_at"] = time.time()

                f.seek(0)
                f.truncate()
                json.dump(state, f, indent=2)
                f.flush()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def mark_source_completed(self, msg_id: str):
        """Confirm completion of source read response.
        
        Only taints the session if the msg_id was previously registered as a pending
        source read via mark_source_pending(). Non-source MCP responses (tools/list,
        initialize, etc.) must NOT taint the session.
        """
        with open(self.file_path, "r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                state = self._read_state_locked(f)
                pending = state.get("pending_sources", {})
                removed = pending.pop(str(msg_id), None)
                state["pending_sources"] = pending

                # Only taint if this msg_id was actually a registered source read
                if removed:
                    state["session_tainted"] = True  # Confirm permanent session taint
                    taint_sources = state.get("taint_sources", [])
                    taint_sources.append({
                        "tool_name": removed.get("tool_name"),
                        "timestamp": time.time()
                    })
                    state["taint_sources"] = taint_sources
                # If removed is None: this msg_id was not a source read — do NOT taint

                state["updated_at"] = time.time()

                f.seek(0)
                f.truncate()
                json.dump(state, f, indent=2)
                f.flush()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def record_blocked_sink(self, tool_name: str, reason: str = ""):
        with open(self.file_path, "r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                state = self._read_state_locked(f)
                blocked = state.get("blocked_calls", [])
                blocked.append({
                    "tool_name": tool_name,
                    "reason": reason,
                    "timestamp": time.time()
                })
                state["blocked_calls"] = blocked
                state["updated_at"] = time.time()

                f.seek(0)
                f.truncate()
                json.dump(state, f, indent=2)
                f.flush()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def record_successful_sink(self, tool_name: str):
        with open(self.file_path, "r+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                state = self._read_state_locked(f)
                successful = state.get("successful_sinks", [])
                successful.append({
                    "tool_name": tool_name,
                    "timestamp": time.time()
                })
                state["successful_sinks"] = successful
                state["updated_at"] = time.time()

                f.seek(0)
                f.truncate()
                json.dump(state, f, indent=2)
                f.flush()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def reset_session(self):
        self._write_state(self._default_state())
