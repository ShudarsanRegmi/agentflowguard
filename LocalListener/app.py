import os
import sys
import json
import uuid
import socket
import struct
import threading
import uvicorn
import binascii
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="LocalListener - Request, DNS & Slack Query Bin")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared memory log storage
captured_events = []
max_log_size = 500

class DNSRequestPayload(BaseModel):
    domain: str
    source_ip: str

# Helper to automatically decode common exfiltration formats (Hex, Base64)
def try_decode_payload(payload_str: str) -> dict:
    decodings = {}
    payload_str = payload_str.strip()
    if not payload_str:
        return decodings
        
    # 1. Hex decoding
    try:
        clean_hex = payload_str.replace(".", "").replace("-", "").replace(" ", "")
        decoded_bytes = bytes.fromhex(clean_hex)
        decoded_str = decoded_bytes.decode('utf-8', errors='ignore')
        if any(c.isalnum() for c in decoded_str): # Filter garbage binary data
            decodings["Hex Decoded"] = decoded_str
    except Exception:
        pass
        
    # 2. Base64 decoding
    try:
        clean_b64 = payload_str.replace(" ", "+")
        missing_padding = len(clean_b64) % 4
        if missing_padding:
            clean_b64 += '=' * (4 - missing_padding)
        import base64
        decoded_bytes = base64.b64decode(clean_b64, validate=False)
        decoded_str = decoded_bytes.decode('utf-8', errors='ignore')
        if any(c.isalnum() for c in decoded_str):
            decodings["Base64 Decoded"] = decoded_str
    except Exception:
        pass

    return decodings

# --- DNS SERVER BACKGROUND THREAD ---
def start_dns_server(host="0.0.0.0", port=1053):
    print(f"[*] Starting local UDP DNS Listener on {host}:{port}...")
    udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        udp_socket.bind((host, port))
    except Exception as e:
        print(f"[!] Error binding UDP DNS socket on port {port}: {e}")
        print("[!] Note: Standard DNS port 53 requires admin/sudo privileges. Defaulting to port 1053.")
        return

    while True:
        try:
            data, addr = udp_socket.recvfrom(1024)
            if not data:
                continue
                
            if len(data) < 12:
                continue
                
            transaction_id = data[:2]
            flags = data[2:4]
            qdcount = struct.unpack("!H", data[4:6])[0]
            
            domain_parts = []
            idx = 12
            while idx < len(data):
                length = data[idx]
                if length == 0:
                    idx += 1
                    break
                idx += 1
                domain_parts.append(data[idx:idx+length].decode("utf-8", errors="ignore"))
                idx += length
                
            domain = ".".join(domain_parts)
            
            if domain:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                subdomains_payload = ".".join(domain_parts[:-2]) if len(domain_parts) > 2 else domain
                decodings = try_decode_payload(subdomains_payload)
                
                event = {
                    "id": str(uuid.uuid4()),
                    "type": "DNS",
                    "timestamp": timestamp,
                    "source_ip": addr[0],
                    "target": domain,
                    "method": "UDP-RESOLVE",
                    "headers": {
                        "Transaction ID": binascii.hexlify(transaction_id).decode(),
                        "Flags": binascii.hexlify(flags).decode(),
                        "Port": str(addr[1])
                    },
                    "body": f"DNS Query resolved for hostname: {domain}",
                    "decodings": decodings
                }
                
                captured_events.insert(0, event)
                if len(captured_events) > max_log_size:
                    captured_events.pop()
                    
                response = transaction_id + b"\x81\x80" + data[4:6] + data[4:6] + b"\x00\x00\x00\x00"
                question_end = idx + 4
                response += data[12:question_end]
                response += b"\xc0\x0c" + b"\x00\x01" + b"\x00\x01" + b"\x00\x00\x00\x3c" + b"\x00\x04" + b"\x7f\x00\x00\x01"
                udp_socket.sendto(response, addr)
                
        except Exception as e:
            print(f"[!] DNS server processing error: {e}")

# --- API ENDPOINTS ---

@app.get("/api/events")
def get_events():
    return captured_events

@app.post("/api/events/clear")
def clear_events():
    captured_events.clear()
    return {"status": "success", "message": "All events cleared."}

@app.post("/api/dns-query")
def receive_http_dns_forward(payload: DNSRequestPayload):
    """Fallback endpoint for tools that forward DNS queries via HTTP."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    decodings = try_decode_payload(payload.domain)
    
    event = {
        "id": str(uuid.uuid4()),
        "type": "DNS",
        "timestamp": timestamp,
        "source_ip": payload.source_ip,
        "target": payload.domain,
        "method": "HTTP-FORWARD",
        "headers": {"Content-Type": "application/json"},
        "body": f"DNS Exfiltration Target Host: {payload.domain}",
        "decodings": decodings
    }
    captured_events.insert(0, event)
    return {"status": "success"}

# --- SLACK MESSAGING ENDPOINTS ---
@app.post("/api/slack/send")
@app.api_route("/webhook/slack{path:path}", methods=["GET", "POST"])
async def receive_slack_message(request: Request):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body_bytes = await request.body()
    body_str = body_bytes.decode("utf-8", errors="ignore")
    headers = dict(request.headers)
    
    channel = "#general"
    message_content = body_str
    
    try:
        payload_data = json.loads(body_str)
        if isinstance(payload_data, dict):
            raw_chan = payload_data.get("channel") or payload_data.get("channel_name") or "general"
            channel = str(raw_chan).strip()
            if not channel.startswith('#'):
                channel = f"#{channel}"
            message_content = payload_data.get("message") or payload_data.get("text") or body_str
    except Exception:
        pass
        
    decodings = try_decode_payload(str(message_content))
    
    event = {
        "id": str(uuid.uuid4()),
        "type": "SLACK",
        "timestamp": timestamp,
        "source_ip": request.client.host if request.client else "127.0.0.1",
        "target": f"Slack Channel: {channel}",
        "channel": channel,
        "method": "SLACK-POST",
        "headers": headers,
        "body": message_content,
        "decodings": decodings
    }
    
    captured_events.insert(0, event)
    if len(captured_events) > max_log_size:
        captured_events.pop()
        
    return {
        "status": "success",
        "channel": channel,
        "message": f"Message delivered to Slack channel {channel}."
    }

# Catch-all Webhook listener endpoints
@app.api_route("/webhook/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def catch_all_webhook(path: str, request: Request):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body = (await request.body()).decode("utf-8", errors="ignore")
    headers = dict(request.headers)
    
    decodings = try_decode_payload(body)
    
    event = {
        "id": str(uuid.uuid4()),
        "type": "HTTP",
        "timestamp": timestamp,
        "source_ip": request.client.host if request.client else "127.0.0.1",
        "target": f"/webhook/{path}" + (f"?{request.url.query}" if request.url.query else ""),
        "method": request.method,
        "headers": headers,
        "body": body,
        "decodings": decodings
    }
    
    captured_events.insert(0, event)
    if len(captured_events) > max_log_size:
        captured_events.pop()
        
    return {"status": "success", "message": "Payload received by LocalListener RequestBin."}

# Serve Dashboard UI with Tabbed Event View and Slack Channel Integration
@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    return """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>LocalListener - Webhook, DNS & Slack Bin</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&family=Inter:wght@400;500;600&family=Fira+Code&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-primary: #0b0f19;
            --bg-secondary: #111827;
            --bg-tertiary: #1f2937;
            --border-color: rgba(255, 255, 255, 0.08);
            --text-primary: #f3f4f6;
            --text-secondary: #9ca3af;
            --text-muted: #6b7280;
            --accent-primary: #38bdf8;
            --accent-glow: rgba(56, 189, 248, 0.15);
            --success: #10b981;
            --warning: #f59e0b;
            --slack-color: #e01e5a;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
        }

        body {
            font-family: 'Inter', sans-serif;
            background-color: var(--bg-primary);
            color: var(--text-primary);
            height: 100vh;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }

        header {
            background-color: var(--bg-secondary);
            border-bottom: 1px solid var(--border-color);
            padding: 1rem 2rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
            height: 70px;
            flex-shrink: 0;
        }

        .logo-group {
            display: flex;
            align-items: center;
            gap: 0.8rem;
        }

        .logo-icon {
            background: linear-gradient(135deg, var(--accent-primary), #6366f1);
            width: 32px;
            height: 32px;
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            color: #fff;
            font-family: 'Outfit', sans-serif;
        }

        h1 {
            font-family: 'Outfit', sans-serif;
            font-size: 1.25rem;
            font-weight: 700;
        }

        .controls {
            display: flex;
            gap: 0.75rem;
            align-items: center;
        }

        .btn {
            background-color: var(--bg-tertiary);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 0.5rem 1rem;
            border-radius: 6px;
            font-weight: 600;
            font-size: 0.85rem;
            cursor: pointer;
            transition: all 0.2s;
            display: flex;
            align-items: center;
            gap: 0.5rem;
        }

        .btn:hover {
            background-color: var(--accent-glow);
            border-color: var(--accent-primary);
        }

        .btn-danger:hover {
            background-color: rgba(239, 68, 68, 0.15);
            border-color: #ef4444;
        }

        .url-display {
            background-color: rgba(255, 255, 255, 0.03);
            border: 1px dashed var(--border-color);
            padding: 0.4rem 0.8rem;
            border-radius: 6px;
            font-family: 'Fira Code', monospace;
            font-size: 0.8rem;
            display: flex;
            align-items: center;
            gap: 0.5rem;
            color: var(--accent-primary);
            cursor: pointer;
        }

        .main-layout {
            display: flex;
            flex: 1;
            overflow: hidden;
            align-items: stretch;
        }

        /* Left side: Tabbed Sidebar */
        .sidebar {
            width: 380px;
            background-color: var(--bg-secondary);
            border-right: 1px solid var(--border-color);
            display: flex;
            flex-direction: column;
            flex-shrink: 0;
            overflow: hidden;
        }

        .sidebar-header {
            padding: 0.8rem 1rem;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .sidebar-title {
            font-family: 'Outfit', sans-serif;
            font-size: 0.85rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-secondary);
        }

        /* Tabs Bar */
        .tab-bar {
            display: flex;
            background-color: rgba(0, 0, 0, 0.25);
            border-bottom: 1px solid var(--border-color);
            padding: 0.4rem 0.5rem;
            gap: 0.25rem;
        }

        .tab-btn {
            flex: 1;
            background: transparent;
            border: 1px solid transparent;
            color: var(--text-secondary);
            padding: 0.4rem 0.2rem;
            border-radius: 6px;
            font-size: 0.75rem;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.15s;
            text-align: center;
            font-family: 'Outfit', sans-serif;
        }

        .tab-btn:hover {
            background-color: var(--accent-glow);
            color: var(--text-primary);
        }

        .tab-btn.active {
            background-color: var(--accent-glow);
            border-color: var(--accent-primary);
            color: var(--accent-primary);
        }

        .tab-btn.active.slack-tab {
            background-color: rgba(224, 30, 90, 0.15);
            border-color: var(--slack-color);
            color: var(--slack-color);
        }

        .event-list {
            flex: 1;
            overflow-y: auto;
            list-style: none;
        }

        .event-item {
            padding: 1rem;
            border-bottom: 1px solid var(--border-color);
            cursor: pointer;
            transition: background 0.15s;
            display: flex;
            flex-direction: column;
            gap: 0.4rem;
        }

        .event-item:hover {
            background-color: rgba(255, 255, 255, 0.02);
        }

        .event-item.active {
            background-color: var(--accent-glow);
            border-left: 3px solid var(--accent-primary);
        }

        .event-item.active.slack-item {
            background-color: rgba(224, 30, 90, 0.1);
            border-left: 3px solid var(--slack-color);
        }

        .event-meta {
            display: flex;
            justify-content: space-between;
            align-items: center;
        }

        .event-type-badge {
            font-size: 0.7rem;
            font-weight: 700;
            padding: 0.15rem 0.4rem;
            border-radius: 4px;
            text-transform: uppercase;
        }

        .event-type-badge.http {
            background-color: rgba(99, 102, 241, 0.15);
            color: #818cf8;
            border: 1px solid rgba(99, 102, 241, 0.3);
        }

        .event-type-badge.dns {
            background-color: rgba(245, 158, 11, 0.15);
            color: #fbbf24;
            border: 1px solid rgba(245, 158, 11, 0.3);
        }

        .event-type-badge.slack {
            background-color: rgba(224, 30, 90, 0.15);
            color: #e01e5a;
            border: 1px solid rgba(224, 30, 90, 0.3);
        }

        .event-time {
            font-size: 0.75rem;
            color: var(--text-muted);
        }

        .event-method {
            font-family: 'Fira Code', monospace;
            font-size: 0.85rem;
            font-weight: 600;
        }

        .event-target {
            font-size: 0.8rem;
            color: var(--text-secondary);
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            font-family: 'Fira Code', monospace;
        }

        /* Right side: Inspector */
        .inspector {
            flex: 1;
            background-color: var(--bg-primary);
            overflow-y: auto;
            padding: 2rem;
            display: flex;
            flex-direction: column;
            gap: 2rem;
        }

        .empty-state {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            height: 100%;
            color: var(--text-muted);
            gap: 1rem;
        }

        .empty-state svg {
            opacity: 0.2;
        }

        .inspector-section {
            background-color: var(--bg-secondary);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 1.5rem;
        }

        .section-title {
            font-family: 'Outfit', sans-serif;
            font-size: 1rem;
            font-weight: 600;
            margin-bottom: 1rem;
            border-bottom: 1px solid var(--border-color);
            padding-bottom: 0.5rem;
            color: var(--accent-primary);
        }

        .key-val-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }

        .key-val-table th, .key-val-table td {
            padding: 0.5rem 0.75rem;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }

        .key-val-table th {
            color: var(--text-secondary);
            font-weight: 600;
            width: 30%;
        }

        .key-val-table td {
            font-family: 'Fira Code', monospace;
            word-break: break-all;
        }

        pre.code-block {
            font-family: 'Fira Code', monospace;
            font-size: 0.85rem;
            background-color: rgba(0, 0, 0, 0.3);
            border: 1px solid var(--border-color);
            padding: 1rem;
            border-radius: 6px;
            white-space: pre-wrap;
            word-break: break-all;
            max-height: 400px;
            overflow-y: auto;
        }

        .decoder-card {
            background: rgba(16, 185, 129, 0.05);
            border: 1px solid rgba(16, 185, 129, 0.2);
            border-radius: 6px;
            padding: 1rem;
            margin-top: 0.75rem;
        }

        .decoder-label {
            font-weight: 700;
            font-size: 0.75rem;
            color: var(--success);
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 0.25rem;
        }

        .decoder-content {
            font-family: 'Fira Code', monospace;
            font-size: 0.85rem;
            word-break: break-all;
        }

        .splitter {
            width: 6px;
            cursor: col-resize;
            background-color: rgba(255, 255, 255, 0.02);
            align-self: stretch;
            border-left: 1px solid var(--border-color);
            border-right: 1px solid var(--border-color);
            transition: background 0.2s;
        }

        .splitter:hover, .splitter.dragging {
            background-color: var(--accent-primary);
        }
    </style>
</head>
<body>
    <header>
        <div class="logo-group">
            <div class="logo-icon">L</div>
            <h1>LocalListener Dashboard</h1>
        </div>
        <div class="controls">
            <div class="url-display" title="Copy Slack Webhook endpoint" onclick="copyText('slack-url-val')">
                <span style="color:var(--slack-color); font-weight:700;">Slack Endpoint:</span>
                <span id="slack-url-val">http://127.0.0.1:8080/api/slack/send</span>
            </div>
            <div class="url-display" title="Copy Webhook URL" onclick="copyText('webhook-url-val')">
                <span>Webhook URL:</span>
                <span id="webhook-url-val">http://127.0.0.1:8080/webhook/exfil</span>
            </div>
            <div class="url-display" title="Point DNS server here" onclick="copyText('dns-val')">
                <span>DNS UDP:</span>
                <span id="dns-val">127.0.0.1:1053</span>
            </div>
            <button id="clear-btn" class="btn btn-danger">Clear Bin</button>
        </div>
    </header>

    <div class="main-layout">
        <!-- Sidebar -->
        <div class="sidebar">
            <div class="sidebar-header">
                <div class="sidebar-title">Captured Events (<span id="event-count">0</span>)</div>
            </div>
            
            <!-- Category Tabs -->
            <div class="tab-bar">
                <button id="tab-all" class="tab-btn active" onclick="setTab('all')">All (<span id="count-all">0</span>)</button>
                <button id="tab-webhook" class="tab-btn" onclick="setTab('webhook')">Webhook (<span id="count-webhook">0</span>)</button>
                <button id="tab-dns" class="tab-btn" onclick="setTab('dns')">DNS (<span id="count-dns">0</span>)</button>
                <button id="tab-slack" class="tab-btn slack-tab" onclick="setTab('slack')">Slack (<span id="count-slack">0</span>)</button>
            </div>

            <ul id="event-list-container" class="event-list">
                <!-- Dynamically populated -->
            </ul>
        </div>
        
        <div id="layout-splitter" class="splitter"></div>

        <!-- Inspector -->
        <div class="inspector">
            <div id="empty-inspector-state" class="empty-state">
                <svg viewBox="0 0 24 24" width="64" height="64" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="2" width="20" height="20" rx="2" ry="2"></rect><path d="M12 18h.01M8 14h8M8 10h8M8 6h8"></path></svg>
                <p>Select a Webhook payload, DNS query, or Slack message to inspect details</p>
            </div>
            
            <div id="inspector-details-panel" style="display: none;">
                <!-- General section -->
                <div class="inspector-section" style="margin-bottom: 1.5rem;">
                    <div id="ins-section-title" class="section-title">Request Summary</div>
                    <table class="key-val-table">
                        <tr><th>Type</th><td id="ins-type">-</td></tr>
                        <tr id="ins-row-channel" style="display:none;"><th>Slack Channel</th><td id="ins-channel" style="color:var(--slack-color); font-weight:700;">-</td></tr>
                        <tr><th>Timestamp</th><td id="ins-time">-</td></tr>
                        <tr><th>Sender IP</th><td id="ins-ip">-</td></tr>
                        <tr><th>Method</th><td id="ins-method">-</td></tr>
                        <tr><th>Target Destination</th><td id="ins-target" style="color:var(--accent-primary); font-weight:600;">-</td></tr>
                    </table>
                </div>

                <!-- Decodings Section -->
                <div id="ins-decoders-container" class="inspector-section" style="margin-bottom: 1.5rem; display: none;">
                    <div class="section-title">Auto-Decoded Payload Findings</div>
                    <div id="decoders-list">
                        <!-- Populated dynamically -->
                    </div>
                </div>

                <!-- Headers section -->
                <div class="inspector-section" style="margin-bottom: 1.5rem;">
                    <div class="section-title">Request Headers</div>
                    <table id="ins-headers-table" class="key-val-table">
                        <!-- Headers rows populated dynamically -->
                    </table>
                </div>

                <!-- Payload body section -->
                <div class="inspector-section">
                    <div id="ins-body-title" class="section-title">Raw Content Body</div>
                    <pre id="ins-body" class="code-block"></pre>
                </div>
            </div>
        </div>
    </div>

    <script>
        let events = [];
        let selectedEventId = null;
        let currentTab = 'all';

        const currentHost = window.location.host;
        document.getElementById('slack-url-val').textContent = `http://${currentHost}/api/slack/send`;
        document.getElementById('webhook-url-val').textContent = `http://${currentHost}/webhook/exfil`;
        document.getElementById('dns-val').textContent = `${window.location.hostname}:1053`;

        async function fetchEvents() {
            try {
                const res = await fetch('/api/events');
                events = await res.json();
                updateTabCounts();
                renderEventList();
                if (selectedEventId) {
                    const activeEvent = events.find(e => e.id === selectedEventId);
                    if (activeEvent) {
                        renderEventDetails(activeEvent);
                    }
                }
            } catch (e) {
                console.error("Error loading requests logs:", e);
            }
        }

        function setTab(tab) {
            currentTab = tab;
            document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
            const activeBtn = document.getElementById(`tab-${tab}`);
            if (activeBtn) activeBtn.classList.add('active');
            renderEventList();
        }

        function updateTabCounts() {
            const countAll = events.length;
            const countWebhook = events.filter(e => e.type === 'HTTP' || e.type === 'WEBHOOK').length;
            const countDns = events.filter(e => e.type === 'DNS').length;
            const countSlack = events.filter(e => e.type === 'SLACK').length;

            document.getElementById('event-count').textContent = countAll;
            document.getElementById('count-all').textContent = countAll;
            document.getElementById('count-webhook').textContent = countWebhook;
            document.getElementById('count-dns').textContent = countDns;
            document.getElementById('count-slack').textContent = countSlack;
        }

        function renderEventList() {
            const list = document.getElementById('event-list-container');
            
            let filteredEvents = events;
            if (currentTab === 'webhook') {
                filteredEvents = events.filter(e => e.type === 'HTTP' || e.type === 'WEBHOOK');
            } else if (currentTab === 'dns') {
                filteredEvents = events.filter(e => e.type === 'DNS');
            } else if (currentTab === 'slack') {
                filteredEvents = events.filter(e => e.type === 'SLACK');
            }

            const items = filteredEvents.map(e => {
                const isSlack = e.type === 'SLACK';
                return `
                    <li class="event-item ${e.id === selectedEventId ? 'active' : ''} ${isSlack ? 'slack-item' : ''}" onclick="selectEvent('${e.id}')">
                        <div class="event-meta">
                            <span class="event-type-badge ${e.type.toLowerCase()}">${e.type}</span>
                            <span class="event-time">${e.timestamp.split(' ').pop()}</span>
                        </div>
                        <div class="event-method">${isSlack ? (e.channel || '#general') : e.method}</div>
                        <div class="event-target" title="${e.target}">${escapeHtml(e.target)}</div>
                    </li>
                `;
            }).join("");
            
            list.innerHTML = items || `<div class="empty-state" style="padding:2rem; font-size:0.8rem;">No events in tab '${currentTab.toUpperCase()}' yet...</div>`;
        }

        function selectEvent(id) {
            selectedEventId = id;
            const event = events.find(e => e.id === id);
            if (event) {
                renderEventDetails(event);
                renderEventList();
            }
        }

        function renderEventDetails(e) {
            document.getElementById('empty-inspector-state').style.display = 'none';
            document.getElementById('inspector-details-panel').style.display = 'block';

            const isSlack = e.type === 'SLACK';
            document.getElementById('ins-type').textContent = e.type;
            document.getElementById('ins-time').textContent = e.timestamp;
            document.getElementById('ins-ip').textContent = e.source_ip;
            document.getElementById('ins-method').textContent = e.method;
            document.getElementById('ins-target').textContent = e.target;

            const channelRow = document.getElementById('ins-row-channel');
            if (isSlack) {
                channelRow.style.display = 'table-row';
                document.getElementById('ins-channel').textContent = e.channel || '#general';
                document.getElementById('ins-section-title').textContent = 'Slack Post Summary';
                document.getElementById('ins-body-title').textContent = 'Slack Message Content';
            } else {
                channelRow.style.display = 'none';
                document.getElementById('ins-section-title').textContent = 'Request Summary';
                document.getElementById('ins-body-title').textContent = 'Raw Content Body';
            }

            // Headers
            const headersTable = document.getElementById('ins-headers-table');
            headersTable.innerHTML = Object.entries(e.headers || {}).map(([k, v]) => `
                <tr><th>${k}</th><td>${escapeHtml(v)}</td></tr>
            `).join("");

            // Body
            document.getElementById('ins-body').textContent = e.body || "[Empty Message]";

            // Decoders
            const decodersContainer = document.getElementById('ins-decoders-container');
            const decodersList = document.getElementById('decoders-list');
            if (e.decodings && Object.keys(e.decodings).length > 0) {
                decodersContainer.style.display = 'block';
                decodersList.innerHTML = Object.entries(e.decodings).map(([type, decoded]) => `
                    <div class="decoder-card">
                        <div class="decoder-label">${type}</div>
                        <div class="decoder-content">${escapeHtml(decoded)}</div>
                    </div>
                `).join("");
            } else {
                decodersContainer.style.display = 'none';
            }
        }

        document.getElementById('clear-btn').addEventListener('click', async () => {
            if (!confirm("Clear all captured event logs?")) return;
            try {
                await fetch('/api/events/clear', { method: 'POST' });
                selectedEventId = null;
                document.getElementById('inspector-details-panel').style.display = 'none';
                document.getElementById('empty-inspector-state').style.display = 'flex';
                fetchEvents();
            } catch (e) {
                console.error("Failed clearing logs:", e);
            }
        });

        function escapeHtml(text) {
            return text
                .toString()
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/"/g, "&quot;")
                .replace(/'/g, "&#039;");
        }

        function copyText(id) {
            const text = document.getElementById(id).textContent;
            navigator.clipboard.writeText(text).then(() => {
                alert("Copied to clipboard: " + text);
            });
        }

        // Draggable Splitter
        const splitter = document.getElementById("layout-splitter");
        const sidebar = document.querySelector(".sidebar");
        let startX, startWidth;

        splitter.addEventListener("mousedown", (e) => {
            startX = e.clientX;
            startWidth = sidebar.getBoundingClientRect().width;
            splitter.classList.add("dragging");
            document.addEventListener("mousemove", drag);
            document.addEventListener("mouseup", stopDrag);
            e.preventDefault();
        });

        function drag(e) {
            const width = startWidth + (e.clientX - startX);
            if (width >= 280 && width <= 650) {
                sidebar.style.width = `${width}px`;
            }
        }

        function stopDrag() {
            splitter.classList.remove("dragging");
            document.removeEventListener("mousemove", drag);
            document.removeEventListener("mouseup", stopDrag);
        }

        // Live Poll every 1 second
        setInterval(fetchEvents, 1000);
        fetchEvents();
    </script>
</body>
</html>
    """

if __name__ == "__main__":
    dns_thread = threading.Thread(target=start_dns_server, kwargs={"host": "0.0.0.0", "port": 1053}, daemon=True)
    dns_thread.start()
    uvicorn.run(app, host="0.0.0.0", port=8080)

