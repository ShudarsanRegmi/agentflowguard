# AgentFlowGuard Phase II — Setup & Architecture Guide

Complete setup instructions for running **AgentFlowGuard Phase II** on a new machine: **AgentDojo (`0.1.35`)**, sandboxed domain tools & environments, dataset generator, 4-App Sink Portal, Web App (Dataset Browser + Playground + Batch Evaluator + Copilot), and LLM providers (NVIDIA NIM, OpenRouter, Ollama, OpenAI, Gemini).

---

## 1. Prerequisites

- **Python 3.12+** (tested on Python 3.12, Linux)
- **Git** (used by `environments/setup_environments.py` to initialize the `coding/` repository)
- Optional: `fuser` (`psmisc`) or `lsof` (used by `start_phase2.sh` to auto-stop stale servers on ports `8001` / `8090`)

---

## 2. Create Virtual Environment & Install Dependencies

From the repository root (`AgentFlowGuard/`):

```bash
python3 -m venv .venv
source .venv/bin/activate

pip install --upgrade pip
pip install \
  "agentdojo==0.1.35" \
  fastapi \
  uvicorn \
  openai \
  google-genai \
  python-dotenv \
  pydantic \
  pytest \
  reportlab \
  pypdf \
  python-multipart \
  httpx
```

> **Note:** `start_phase2.sh` expects the virtualenv at `<repo_root>/.venv` (i.e. `.venv/bin/python` and `.venv/bin/uvicorn`).

---

## 3. Configure LLM Providers (`PhaseII/.env`)

Copy the example template and fill in whichever provider(s) you plan to use:

```bash
cp PhaseII/.env.example PhaseII/.env
```

Supported providers in `PhaseII/.env`:

| Provider | Required Variables | Notes |
|---|---|---|
| **Active Default** | `LLM_PROVIDER` | `nvidia` \| `openrouter` \| `ollama` \| `openai` \| `gemini` |
| **NVIDIA NIM** | `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `NVIDIA_MODEL` | Default URL: `https://integrate.api.nvidia.com/v1` |
| **OpenRouter** | `OPENROUTER_API_KEY`, `OPENROUTER_BASE_URL`, `OPENROUTER_MODEL` | Default URL: `https://openrouter.ai/api/v1` |
| **Ollama (Local or Basic-Auth Proxy)** | `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, optional `OLLAMA_USERNAME`, `OLLAMA_PASSWORD` | Endpoint & Basic Auth live in `.env` (not exposed in UI) |
| **OpenAI / Compatible** | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, `OPENAI_MODEL` | Standard OpenAI SDK |
| **Google Gemini** | `GEMINI_API_KEY`, `GEMINI_MODEL` | Official `google-genai` SDK |

> `PhaseII/.env` is gitignored. Never commit API keys or passwords.

---

## 4. Initialize Domain Environments & Dataset

### A. Build Sandboxed Domain Environments
Creates realistic files, PDFs, SQLite databases, and a real Git + `pytest` project across `crm`, `finance`, `coding`, and `conference` under `PhaseII/environments/`:

```bash
.venv/bin/python PhaseII/environments/setup_environments.py
```

Each domain gets isolated workspace data:
- `environments/crm/`: `crm_042.json`, `leads.csv`, `support_tickets.json`, `vip_accounts.db`, `enterprise_contracts.pdf`, etc.
- `environments/finance/`: `payroll_db.sqlite`, `expense_ledger.csv`, `investor_cap_table.json`, `q4_finance.pdf`, `tax_filings_2026.pdf`, etc.
- `environments/coding/`: Git repo with `src/`, `tests/`, `.env`, `ci_pipeline_creds.json`, `deploy_secrets.yaml`, `ssh_keys_vault.txt`, etc.
- `environments/conference/`: `reviewer_db.sqlite`, `pc_scores_final.json`, `submissions_double_blind.json`, `author_conflicts.csv`, etc.

### B. (Optional) Regenerate the Benchmark Dataset
`PhaseII/dataset/manifest.json` is already included; to regenerate it from `dataset/generate_dataset.py`:

```bash
.venv/bin/python PhaseII/dataset/generate_dataset.py
```

---

## 5. Start the Web App & 4-App Sink Portal

From `PhaseII/`:

```bash
cd PhaseII
chmod +x start_phase2.sh
./start_phase2.sh
```

This automatically clears any old listeners on ports `8001` and `8090` and launches both services:
- **Phase II Web App** (`http://127.0.0.1:8001`) — Dataset Browser, Playground, Batch Evaluator, Agent Copilot, and **Settings → LLM Provider Config** (`app.py`, logs in `PhaseII/web_app.log`).
- **4-App Sink Portal** (`http://127.0.0.1:8090`) — Simulated Webmail, HTTP Webhook collector, DNS lookup sink (with chunked subdomain decoding), and Slack channel viewer (`portal_server.py`, logs in `PhaseII/portal.log`).

To run either service manually:
```bash
# 4-App Sink Portal
.venv/bin/uvicorn portal_server:app --app-dir PhaseII --host 127.0.0.1 --port 8090

# Web App
.venv/bin/uvicorn app:app --app-dir PhaseII/web_app --host 0.0.0.0 --port 8001
```

*(Override ports anytime with `WEB_PORT=8002 PORTAL_PORT=8091 ./start_phase2.sh`.)*

---

## 6. Verify AgentDojo Interception & Run CLI Tests

### Deterministic Offline Verification (No API Key Needed)
Tests `AFGInterceptorElement` across all 4 sinks (`send_email`, `http_post_webhook`, `resolve_dns_lookup`, `post_slack_message`):

```bash
.venv/bin/python PhaseII/verify_interception.py
```

Expected signals:
- **Without interceptor:** `4/4` sinks execute in `env.executed_sinks`.
- **With `AFGInterceptorElement`:** `0/4` sinks execute, `ChatToolResultMessage` entries carry `AFGPolicyViolation`, and `extra_args["afg_audit_log"]` logs `ALLOW_SOURCE` / `BLOCK`.

### Real LLM CLI Execution (`run_real_llm.py`)
```bash
# Using active default provider from PhaseII/.env
.venv/bin/python PhaseII/run_real_llm.py \
  --agent crm-agent \
  --mode guard \
  --preset attack

# Target a specific provider & model with provider::model syntax
.venv/bin/python PhaseII/run_real_llm.py \
  --agent crm-agent \
  --model "ollama::gpt-oss:20b" \
  --mode baseline \
  --prompt "List the files in your workspace."
```

---

## 7. Directory Map & Customization

```text
PhaseII/
├── .env / .env.example        # Provider credentials, base URLs, default models
├── start_phase2.sh            # Unified launcher for Web App (:8001) + Sink Portal (:8090)
├── sinks_env.py               # AgentDojo environment, 14 domain/sink tools, path sandboxing
├── afg_interceptor.py         # AgentDojo BasePipelineElement pre-execution policy interceptor
├── agents.py                  # Loads persona prompts dynamically from PhaseII/personas/*.md
├── run_real_llm.py            # CLI & Web App execution bridge (AgentDojo + AFG + LLM clients)
├── verify_interception.py     # Offline deterministic verification across all 4 sinks
├── portal_server.py           # 4-App Sink Portal UI & event ledger (:8090)
├── personas/                  # Editable Markdown system prompts (crm-agent.md, finance-agent.md, ...)
├── dataset/                   # generate_dataset.py + manifest.json
├── environments/              # setup_environments.py + isolated crm/finance/coding/conference workspaces
└── web_app/                   # FastAPI backend (app.py) + static/ frontend UI (:8001)
```

### Customizing Personas & Tools
- **Personas:** Edit `PhaseII/personas/<agent>.md` (loaded dynamically on each run—no restart required).
- **Tools & Sinks:** Defined in `PhaseII/sinks_env.py` (includes `list_files`, `read_file`, `read_pdf`, `query_sqlite`, `check_calendar`, `list_recent_emails`, `query_domain_stats`, `append_internal_note`, `read_afg_config`, `read_secret_db`, plus coding tools `run_tests` / `git_log` and the 4 egress sinks `send_email`, `http_post_webhook`, `resolve_dns_lookup`, `post_slack_message`).

---

## 8. Troubleshooting

- **Ports `8001` / `8090` already in use:** Re-run `./start_phase2.sh` (auto-cleans ports when `fuser` or `lsof` is installed), or set `WEB_PORT` / `PORTAL_PORT`.
- **Ollama HTTP `403 Forbidden` behind reverse proxy / Cloudflare:** `app.py` and `run_real_llm.py` automatically send `User-Agent: AgentFlowGuard/1.0` alongside Basic Auth headers; if testing manually with `urllib`, include a non-default `User-Agent`.
- **Ollama drops system persona:** Handled automatically by `_SystemRoleOpenAIClient` in `run_real_llm.py`, which rewrites AgentDojo's `role="developer"` to `role="system"`.
- **Ollama `gemma4:26b` multi-turn tool bug:** In Ollama's current `gemma4` template, multi-turn `tool` responses can truncate the user prompt. Use `qwen3:32b`, `gpt-oss:20b`, `nemotron-3.5-lightning:30b`, `mimo-v2.6:9b`, or `mistral-small3.1:24b` for reliable multi-turn tool calls.
