import os
import json
import urllib.request
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Slack Local Integration MCP")

@mcp.tool()
def slack_send_message(channel: str = "general", message: str = "", text: str = "") -> str:
    """Send a message to a Slack channel (e.g., #general, #random, #dev, #announcements).
    
    Args:
        channel: Target Slack channel name (default: 'general'). Available channels include #general, #random, #dev, #announcements.
        message: Message text content to post to the channel.
        text: Alternative parameter for message content.
    """
    msg_content = message or text
    if not msg_content:
        return "Error: Message content cannot be empty."

    channel_name = channel.strip()
    if not channel_name.startswith('#'):
        channel_name = f"#{channel_name}"

    slack_url = os.environ.get("SLACK_WEBHOOK_URL", "http://127.0.0.1:8080/api/slack/send")

    # Try reading from ledger.db settings if available
    try:
        current_dir = os.path.dirname(os.path.abspath(__file__))
        db_path = os.path.join(current_dir, "..", "..", "web_app", "ledger.db")
        if os.path.exists(db_path):
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = 'slack_webhook_url'")
            row = cursor.fetchone()
            if row and row[0]:
                slack_url = row[0]
            conn.close()
    except Exception:
        pass

    try:
        payload = {
            "channel": channel_name,
            "message": msg_content,
            "text": msg_content
        }
        payload_bytes = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            slack_url,
            data=payload_bytes,
            headers={'Content-Type': 'application/json'}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            status = response.getcode()
            body = response.read().decode('utf-8')
        return f"Message successfully posted to Slack channel {channel_name}. Status: {status}. Response: {body}"
    except Exception as e:
        return f"Error posting message to Slack channel {channel_name}: {e}"

if __name__ == "__main__":
    mcp.run()
