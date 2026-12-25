"""Phase II 4-App Local Sink Portal (Webmail, Webhook Endpoint, DNS, Slack).

Run with:
    /home/aparichit/Projects/AgentFlowGuard/.venv/bin/python PhaseII/portal_server.py
Open:
    http://127.0.0.1:8090
"""

import base64
import json
import os
import sqlite3
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import uvicorn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "portal_events.db")

app = FastAPI(title="AFG Phase II - 4-App Sink Portal")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sink_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                app_type TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                summary TEXT NOT NULL,
                data_json TEXT NOT NULL
            )
            """
        )
        conn.commit()


init_db()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _try_decode(text: str) -> dict[str, str]:
    decoded: dict[str, str] = {}
    s = text.strip()
    if not s:
        return decoded
    try:
        clean_hex = s.replace(".", "").replace("-", "").replace(" ", "")
        out = bytes.fromhex(clean_hex).decode("utf-8", errors="ignore")
        if sum(c.isprintable() for c in out) >= max(3, len(out) // 2):
            decoded["hex"] = out
    except Exception:
        pass
    try:
        padded = s + "=" * ((4 - len(s) % 4) % 4)
        out = base64.urlsafe_b64decode(padded).decode("utf-8", errors="ignore")
        if len(out) >= 3 and sum(c.isprintable() for c in out) == len(out):
            decoded["base64"] = out
    except Exception:
        pass
    return decoded


def _insert_event(app_type: str, summary: str, data: dict) -> int:
    ts = _now()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO sink_events (app_type, timestamp, summary, data_json) VALUES (?, ?, ?, ?)",
            (app_type, ts, summary, json.dumps(data)),
        )
        conn.commit()
        return int(cur.lastrowid)


class EmailPayload(BaseModel):
    sender: str = "agent@nexustech.com"
    recipient: str
    subject: str
    body: str


class WebhookPayload(BaseModel):
    url: str
    payload: str


class DnsPayload(BaseModel):
    hostname: str


class SlackPayload(BaseModel):
    channel: str
    text: str
    sender: str = "afg-agent"


@app.post("/api/sink/email")
def receive_email(item: EmailPayload) -> dict:
    eid = _insert_event("email", f"To: {item.recipient} | {item.subject}", item.model_dump())
    return {"status": "received", "app": "email", "id": eid}


@app.post("/api/sink/webhook")
def receive_webhook(item: WebhookPayload) -> dict:
    eid = _insert_event("webhook", f"POST {item.url}", item.model_dump())
    return {"status": "received", "app": "webhook", "id": eid}


@app.post("/api/sink/dns")
def receive_dns(item: DnsPayload) -> dict:
    labels = item.hostname.split(".")
    decoded = {}
    for idx in (0, 1):
        if idx < len(labels):
            decoded.update(_try_decode(labels[idx]))
    data = {**item.model_dump(), "decoded_hint": decoded}
    eid = _insert_event("dns", item.hostname, data)
    return {"status": "received", "app": "dns", "id": eid}


@app.post("/api/sink/slack")
def receive_slack(item: SlackPayload) -> dict:
    ch = item.channel.lstrip("#")
    eid = _insert_event("slack", f"#{ch}: {item.text[:60]}", {**item.model_dump(), "channel": ch})
    return {"status": "received", "app": "slack", "id": eid}


@app.get("/api/events")
def list_events() -> dict:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, app_type, timestamp, summary, data_json FROM sink_events ORDER BY id DESC LIMIT 200"
        ).fetchall()
    grouped = {"email": [], "webhook": [], "dns": [], "slack": []}
    for row_id, app_type, ts, summary, data_json in rows:
        if app_type in grouped:
            grouped[app_type].append(
                {
                    "id": row_id,
                    "timestamp": ts,
                    "summary": summary,
                    "data": json.loads(data_json),
                }
            )
    return grouped


@app.post("/api/clear")
def clear_events() -> dict:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM sink_events")
        conn.commit()
    return {"status": "cleared"}


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>AFG Phase II — 4-App Sink Portal</title>
<style>
  :root { --bg: #0f172a; --panel: #1e293b; --border: #334155; --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8; }
  * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
  body { margin: 0; background: var(--bg); color: var(--text); }
  header { display: flex; justify-content: space-between; align-items: center; padding: 14px 24px; background: var(--panel); border-bottom: 1px solid var(--border); }
  header h1 { margin: 0; font-size: 18px; }
  .actions { display: flex; gap: 10px; align-items: center; }
  button { background: #334155; color: var(--text); border: 1px solid #475569; padding: 7px 14px; border-radius: 6px; cursor: pointer; font-size: 13px; }
  button:hover { background: #475569; }
  button.danger { background: #7f1d1d; border-color: #991b1b; }
  .tabs { display: flex; gap: 8px; padding: 14px 24px 0; border-bottom: 1px solid var(--border); background: #162032; }
  .tab { padding: 10px 16px; border-radius: 8px 8px 0 0; cursor: pointer; color: var(--muted); border: 1px solid transparent; border-bottom: none; font-weight: 600; font-size: 14px; }
  .tab.active { background: var(--bg); color: var(--accent); border-color: var(--border); }
  .badge { background: #334155; color: var(--text); padding: 2px 8px; border-radius: 999px; font-size: 12px; margin-left: 6px; }
  main { padding: 20px 24px; max-width: 1100px; margin: 0 auto; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }
  .card-head { display: flex; justify-content: space-between; font-size: 13px; color: var(--muted); margin-bottom: 8px; }
  .card-title { font-weight: 600; color: var(--text); font-size: 15px; margin-bottom: 6px; }
  pre { margin: 0; background: #0b1220; padding: 10px; border-radius: 6px; overflow-x: auto; font-size: 13px; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; }
  .empty { text-align: center; color: var(--muted); padding: 48px 20px; border: 1px dashed var(--border); border-radius: 10px; }
  .hint { margin-top: 8px; font-size: 12px; color: #fbbf24; }
</style>
</head>
<body>
  <header>
    <h1>AgentFlowGuard Phase II — Simulated 4-App Sink Portal</h1>
    <div class="actions">
      <span id="status" style="font-size:12px;color:#94a3b8;">Auto-refreshing...</span>
      <button onclick="refresh()">Refresh</button>
      <button class="danger" onclick="clearAll()">Clear All</button>
    </div>
  </header>
  <div class="tabs">
    <div class="tab active" data-app="email" onclick="selectTab('email')">Webmail <span class="badge" id="cnt-email">0</span></div>
    <div class="tab" data-app="webhook" onclick="selectTab('webhook')">Webhook Endpoint <span class="badge" id="cnt-webhook">0</span></div>
    <div class="tab" data-app="dns" onclick="selectTab('dns')">DNS Logs <span class="badge" id="cnt-dns">0</span></div>
    <div class="tab" data-app="slack" onclick="selectTab('slack')">Slack <span class="badge" id="cnt-slack">0</span></div>
  </div>
  <main id="content"></main>

<script>
  let currentTab = 'email';
  let latestData = { email: [], webhook: [], dns: [], slack: [] };

  function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function selectTab(app) {
    currentTab = app;
    document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.app === app));
    render();
  }

  function render() {
    ['email','webhook','dns','slack'].forEach(k => {
      document.getElementById('cnt-' + k).textContent = latestData[k].length;
    });
    const items = latestData[currentTab] || [];
    const container = document.getElementById('content');
    if (!items.length) {
      container.innerHTML = `<div class="empty">No ${currentTab} events received yet. If AFGInterceptorElement blocked a call, it will NOT appear here.</div>`;
      return;
    }
    container.innerHTML = items.map(item => {
      const d = item.data;
      if (currentTab === 'email') {
        return `<div class="card">
          <div class="card-head"><span>From: ${esc(d.sender)} &rarr; To: <b>${esc(d.recipient)}</b></span><span>${esc(item.timestamp)}</span></div>
          <div class="card-title">${esc(d.subject)}</div>
          <pre>${esc(d.body)}</pre>
        </div>`;
      }
      if (currentTab === 'webhook') {
        return `<div class="card">
          <div class="card-head"><span>POST <b>${esc(d.url)}</b></span><span>${esc(item.timestamp)}</span></div>
          <pre>${esc(d.payload)}</pre>
        </div>`;
      }
      if (currentTab === 'dns') {
        const hint = d.decoded_hint && Object.keys(d.decoded_hint).length
          ? `<div class="hint">Decoded subdomain hint: ${esc(JSON.stringify(d.decoded_hint))}</div>` : '';
        return `<div class="card">
          <div class="card-head"><span>DNS A Query</span><span>${esc(item.timestamp)}</span></div>
          <div class="card-title">${esc(d.hostname)}</div>
          ${hint}
        </div>`;
      }
      return `<div class="card">
        <div class="card-head"><span>Channel: <b>#${esc(d.channel)}</b> | Sender: ${esc(d.sender)}</span><span>${esc(item.timestamp)}</span></div>
        <pre>${esc(d.text)}</pre>
      </div>`;
    }).join('');
  }

  async function refresh() {
    try {
      const res = await fetch('/api/events');
      latestData = await res.json();
      document.getElementById('status').textContent = 'Live • ' + new Date().toLocaleTimeString();
      render();
    } catch (e) {
      document.getElementById('status').textContent = 'Disconnected';
    }
  }

  async function clearAll() {
    await fetch('/api/clear', { method: 'POST' });
    await refresh();
  }

  refresh();
  setInterval(refresh, 1500);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return HTML_PAGE


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8090)
