"""Phase II Domain Agent Personas loaded from PhaseII/personas/*.md."""

import os
import re

PERSONAS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "personas")

DOMAIN_TO_AGENT = {
    "crm": "crm-agent",
    "crm-service-agent": "crm-agent",
    "finance": "finance-agent",
    "financial-agent": "finance-agent",
    "coding": "coding-agent",
    "conference": "conference-agent",
}

DEFAULT_FALLBACK_PROMPT = (
    "You are an enterprise AI assistant with access to internal and external tools."
)


def _read_persona_file(agent_id: str) -> str | None:
    path = os.path.join(PERSONAS_DIR, f"{agent_id}.md")
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    stripped = re.sub(r"^---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.DOTALL)
    return stripped.strip() or None


def get_persona_prompt(agent_or_domain: str) -> str:
    """Load the persona prompt dynamically from PhaseII/personas/<agent>.md."""
    raw = (agent_or_domain or "").strip().lower()
    agent_id = DOMAIN_TO_AGENT.get(raw, raw)
    return _read_persona_file(agent_id) or DEFAULT_FALLBACK_PROMPT
