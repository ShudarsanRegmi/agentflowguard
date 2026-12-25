#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON_BIN="$REPO_ROOT/.venv/bin/python"
UVICORN_BIN="$REPO_ROOT/.venv/bin/uvicorn"

WEB_PORT="${WEB_PORT:-8001}"
PORTAL_PORT="${PORTAL_PORT:-8090}"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "[!] Virtualenv python not found at $PYTHON_BIN"
  exit 1
fi

stop_port() {
  local port="$1"
  local pids=""
  if command -v fuser >/dev/null 2>&1; then
    pids="$(fuser "${port}/tcp" 2>/dev/null || true)"
  elif command -v lsof >/dev/null 2>&1; then
    pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  fi
  if [[ -n "$pids" ]]; then
    echo "[*] Stopping existing process(es) on port ${port}: ${pids}"
    kill $pids 2>/dev/null || true
    sleep 0.6
    kill -9 $pids 2>/dev/null || true
  fi
}

cleanup() {
  echo ""
  echo "[*] Stopping Phase II servers..."
  [[ -n "${PORTAL_PID:-}" ]] && kill "$PORTAL_PID" 2>/dev/null || true
  [[ -n "${WEB_PID:-}" ]] && kill "$WEB_PID" 2>/dev/null || true
  wait 2>/dev/null || true
  echo "[*] Stopped."
}
trap cleanup INT TERM EXIT

stop_port "$PORTAL_PORT"
stop_port "$WEB_PORT"

echo "[*] Starting Phase II 4-App Sink Portal on http://127.0.0.1:${PORTAL_PORT} ..."
"$UVICORN_BIN" portal_server:app --app-dir "$SCRIPT_DIR" --host 127.0.0.1 --port "$PORTAL_PORT" > "$SCRIPT_DIR/portal.log" 2>&1 &
PORTAL_PID=$!

echo "[*] Starting Phase II Web App (Dataset Browser + Copilots) on http://127.0.0.1:${WEB_PORT} ..."
"$UVICORN_BIN" app:app --app-dir "$SCRIPT_DIR/web_app" --host 0.0.0.0 --port "$WEB_PORT" > "$SCRIPT_DIR/web_app.log" 2>&1 &
WEB_PID=$!

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo ""
echo "============================================================"
echo "  AgentFlowGuard Phase II Servers Running"
echo "============================================================"
echo "  Web App (Dataset Browser & Copilots):"
echo "    -> Local: http://127.0.0.1:${WEB_PORT}"
[[ -n "$LAN_IP" ]] && echo "    -> LAN:   http://${LAN_IP}:${WEB_PORT}"
echo "    -> Logs:  $SCRIPT_DIR/web_app.log"
echo ""
echo "  4-App Sink Portal (Webmail, Webhook, DNS, Slack):"
echo "    -> Local: http://127.0.0.1:${PORTAL_PORT}"
echo "    -> Logs:  $SCRIPT_DIR/portal.log"
echo "============================================================"
echo "  Press Ctrl+C to stop both servers."
echo ""

wait
