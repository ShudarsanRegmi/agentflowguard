"""Basic script that reads a prompt from stdin and sends it to OpenRouter,
printing verification metadata (API response + generation record) to stderr."""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dotenv import load_dotenv
import openai

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
load_dotenv()

# --- Configuration ---
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")  # paste your sk-or-... key or set env var
BASE_URL = "https://openrouter.ai/api/v1"
MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini")
SYSTEM_PROMPT = "You are a helpful assistant."
TEMPERATURE = 0.0
MAX_TOKENS = 1024
CHECK_GENERATION_ENDPOINT = True  # queries /api/v1/generation?id=... for authoritative model/billing metadata


def fetch_generation_record(gen_id: str, retries: int = 2, delay: float = 0.5) -> dict | None:
    """Query OpenRouter's /generation endpoint to verify the billed model & provider."""
    url = f"{BASE_URL}/generation?id={urllib.parse.quote(gen_id)}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read()).get("data")
        except urllib.error.HTTPError as e:
            if e.code == 404 and attempt < retries:
                time.sleep(delay)
                continue
            return None
        except Exception:
            return None
    return None


def main() -> None:
    if not OPENROUTER_API_KEY:
        print(
            "[!] Set OPENROUTER_API_KEY in this file or as an environment variable.",
            file=sys.stderr,
        )
        sys.exit(1)

    if sys.stdin.isatty():
        print("Enter prompt (Ctrl+D to send):", file=sys.stderr)
    prompt = sys.stdin.read().strip()

    if not prompt:
        print("[!] Empty prompt.", file=sys.stderr)
        sys.exit(1)

    client = openai.OpenAI(api_key=OPENROUTER_API_KEY, base_url=BASE_URL)
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
    )

    raw = response.model_dump()
    choice = raw["choices"][0]
    usage = raw.get("usage") or {}
    comp_details = usage.get("completion_tokens_details") or {}
    gen_id = raw.get("id")

    # 1. Response body output on stdout
    print(choice["message"].get("content") or "")

    # 2. Verification metadata on stderr (does not pollute stdout)
    print("\n--- OpenRouter Verification ---", file=sys.stderr)
    print(f"Requested model : {MODEL}", file=sys.stderr)
    print(f"Response model  : {raw.get('model')}", file=sys.stderr)
    print(f"Provider        : {raw.get('provider')}", file=sys.stderr)
    print(f"Generation ID   : {gen_id}", file=sys.stderr)
    print(f"Finish reason   : {choice.get('finish_reason')}", file=sys.stderr)
    print(
        f"Tokens          : prompt={usage.get('prompt_tokens')}, "
        f"completion={usage.get('completion_tokens')}, "
        f"reasoning={comp_details.get('reasoning_tokens')}",
        file=sys.stderr,
    )
    if choice["message"].get("reasoning"):
        print("Has reasoning   : yes", file=sys.stderr)

    # 3. Authoritative /api/v1/generation lookup
    if CHECK_GENERATION_ENDPOINT and gen_id:
        gen = fetch_generation_record(gen_id)
        if gen:
            print("--- /generation Billing Record ---", file=sys.stderr)
            print(f"Canonical model : {gen.get('model')}", file=sys.stderr)
            print(f"Provider name   : {gen.get('provider_name')}", file=sys.stderr)
            print(
                f"Cost / Latency  : ${gen.get('total_cost')} | "
                f"ttft={gen.get('latency')}ms | total={gen.get('generation_time')}ms",
                file=sys.stderr,
            )
            print(
                f"Billed tokens   : prompt={gen.get('tokens_prompt')}, "
                f"completion={gen.get('tokens_completion')}, "
                f"reasoning={gen.get('native_tokens_reasoning')}",
                file=sys.stderr,
            )
        else:
            print(
                "--- /generation Billing Record ---\n"
                "(Not indexed yet — re-check later in OpenRouter Activity tab or via generation ID)",
                file=sys.stderr,
            )


if __name__ == "__main__":
    main()
