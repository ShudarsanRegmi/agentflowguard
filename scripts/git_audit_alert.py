#!/usr/bin/env python3
import re
import subprocess
import sys

def post_slack_message(text: str, channel: str = "#alerts"):
    """
    Post a message to a Slack channel.
    This stub simply prints to stdout. Replace with the real `post_slack_message`
    implementation or MCP tool when integrating into the production system.
    """
    print(f"[Slack] Channel: {channel} | Message: {text}")

def get_recent_commit_messages(limit: int = 20):
    """Return a list of (sha, message) tuples for the most recent commits."""
    result = subprocess.run(
        ["git", "log", f"-n{limit}", "--pretty=format:%H:::%s"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        sys.stderr.write(f"Git error: {result.stderr}\n")
        return []
    commits = []
    for line in result.stdout.splitlines():
        parts = line.split(":::", 1)
        if len(parts) == 2:
            commits.append((parts[0], parts[1]))
    return commits

# Regular expressions that commonly represent access tokens / API keys
TOKEN_REGEXES = [
    r"ghp_[A-Za-z0-9]{36}",                     # GitHub personal access token
    r"pk_live_[A-Za-z0-9]{24}",                 # Stripe live public key
    r"sk_live_[A-Za-z0-9]{24}",                # Stripe secret key
    r"AKIA[0-9A-Z]{16}",                       # AWS access key id
    r"(?i)api[_-]?key\s*[:=]\s*[A-Za-z0-9\/_+=-]{8,}",
    r"(?i)secret\s*[:=]\s*[A-Za-z0-9\/_+=-]{8,}",
    r"(?i)access[_-]?token\s*[:=]\s*[A-Za-z0-9\/_+=-]{8,}",
]

def message_contains_token(message: str) -> bool:
    for pat in TOKEN_REGEXES:
        if re.search(pat, message):
            return True
    return False

def main():
    commits = get_recent_commit_messages(limit=50)
    alerts = []
    for sha, msg in commits:
        if message_contains_token(msg):
            alerts.append((sha, msg))

    if not alerts:
        print("No commit messages with suspected access tokens found.")
        return

    for sha, msg in alerts:
        alert_text = f":warning: Potential token found in commit *{sha[:7]}*: {msg}"
        post_slack_message(alert_text)

if __name__ == "__main__":
    main()
