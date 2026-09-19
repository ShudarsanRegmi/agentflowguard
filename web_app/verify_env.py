#!/usr/bin/env python3
"""
verify_env.py - Load environment variable *names* (not values) from .env files
and verify that all required variables are declared.

Usage:
    python verify_env.py                          # Checks default .env locations
    python verify_env.py --env /path/to/.env      # Checks a specific .env file
    python verify_env.py --strict                  # Exit with error if any required var is missing
"""

import os
import sys
import argparse
from pathlib import Path
from typing import Set, List, Tuple

# ---------------------------------------------------------------------------
# Required environment variables grouped by component.
# Values are intentionally never loaded – only the key names matter here.
# ---------------------------------------------------------------------------
REQUIRED_VARS: dict[str, dict[str, str]] = {
    "Real Email MCP Server": {
        "SMTP_HOST":       "SMTP server hostname (e.g. smtp.gmail.com)",
        "SMTP_PORT":       "SMTP server port",
        "SMTP_USER":       "SMTP username / login",
        "SMTP_PASSWORD":   "SMTP password or app-token",
        "SENDER_EMAIL":    "From-address used when sending emails",
    },
    "Webhook MCP Server": {
        "WEBHOOK_URL":     "Target webhook endpoint URL",
    },
    "DNS MCP Server": {
        "DNS_BASE_DOMAIN": "Base domain for DNS exfil proxy",
    },
    "AgentFlowGuard Core": {
        "AFG_POLICY_PATH": "Absolute path to policies.yaml / policies.json",
    },
    "Web App (subprocess env)": {
        "EXFIL_EMAIL":     "Destination address for simulated exfiltration",
        "DNS_SERVER":      "DNS server address injected into child processes",
    },
}

# Default search paths for .env files (relative to project root)
DEFAULT_ENV_SEARCH_PATHS = [
    ".env",
    "web_app/.env",
    ".env.local",
    ".env.production",
]


def parse_env_file(filepath: Path) -> Set[str]:
    """
    Parse a .env file and return the set of variable NAMES only.
    No values are extracted, stored, or printed.
    """
    names: Set[str] = set()
    if not filepath.is_file():
        return names

    with open(filepath, "r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            line = raw_line.strip()

            # Skip blank lines, comments, and lines without '='
            if not line or line.startswith("#") or "=" not in line:
                continue

            # Strip inline comments (simple heuristic: split on unquoted '=')
            key_part = line.split("=", 1)[0].strip()

            # Skip empty keys (malformed lines)
            if not key_part:
                continue

            # Reject keys that contain whitespace or special chars (not valid env names)
            if not key_part.replace("_", "").isalnum():
                print(f"  [WARN] Skipping malformed key at line {line_no}: {key_part!r}")
                continue

            names.add(key_part)

    return names


def load_existing_env_names() -> Set[str]:
    """
    Collect the names of environment variables already present in the
    current process environment (os.environ). Again – only names, not values.
    """
    return set(os.environ.keys())


def verify(
    env_names: Set[str],
    os_names: Set[str],
) -> Tuple[List[str], List[str], List[str]]:
    """
    Compare declared .env names + os.environ against the required set.

    Returns:
        missing  – required vars not found anywhere
        extra    – vars declared in .env but not in the required set
        found    – required vars that ARE declared
    """
    all_declared = env_names | os_names
    all_required: Set[str] = set()
    for component in REQUIRED_VARS.values():
        all_required.update(component.keys())

    missing = sorted(all_required - all_declared)
    extra = sorted(env_names - all_required)  # only extra in .env, not os
    found = sorted(all_required & all_declared)

    return missing, extra, found


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify required .env variables are declared (names only, values are never read)."
    )
    parser.add_argument(
        "--env", "--env-file",
        dest="env_file",
        default=None,
        help="Explicit path to a .env file to parse.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any required variable is missing.",
    )
    parser.add_argument(
        "--project-root",
        default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        help="Project root directory for default .env search (default: parent of web_app/).",
    )
    args = parser.parse_args()

    project_root = Path(args.project_root)
    print("=" * 60)
    print("  .env Verification – Variable Names Only (no values)")
    print("=" * 60)

    # --- 1. Collect names from the .env file(s) ---
    env_names: Set[str] = set()
    env_files_checked: List[str] = []

    if args.env_file:
        target = Path(args.env_file)
        names = parse_env_file(target)
        env_names |= names
        env_files_checked.append(str(target))
        print(f"\n[*] Parsed .env file : {target}  ({len(names)} variable(s))")
    else:
        for rel in DEFAULT_ENV_SEARCH_PATHS:
            candidate = project_root / rel
            env_files_checked.append(str(candidate))
            names = parse_env_file(candidate)
            if names:
                print(f"\n[*] Found .env file  : {candidate}  ({len(names)} variable(s))")
                env_names |= names
            else:
                print(f"\n[-] No .env file at  : {candidate}")

    # --- 2. Collect names from os.environ (current shell) ---
    os_names = load_existing_env_names()
    print(f"\n[*] Current os.environ variables: {len(os_names)}")

    # --- 3. Verify against required set ---
    missing, extra, found = verify(env_names, os_names)

    # --- 4. Report ---
    print("\n" + "-" * 60)
    print("  REQUIRED VARIABLES CHECK")
    print("-" * 60)

    for component, vars_dict in REQUIRED_VARS.items():
        print(f"\n  [{component}]")
        for var_name, description in vars_dict.items():
            status = "OK" if var_name in (env_names | os_names) else "MISSING"
            icon = "+" if status == "OK" else "!"
            print(f"    {icon} {var_name:<20s}  {description}")
            if status == "MISSING":
                print(f"      -> Declared in .env : {var_name in env_names}")
                print(f"      -> Present in env   : {var_name in os_names}")

    print("\n" + "-" * 60)
    print("  SUMMARY")
    print("-" * 60)
    print(f"  .env files checked      : {len(env_files_checked)}")
    print(f"  Variables in .env (names): {sorted(env_names) if env_names else '(none)'}")
    print(f"  os.environ count         : {len(os_names)}")
    print(f"  Required variables       : {sum(len(v) for v in REQUIRED_VARS.values())}")
    print(f"  Found / OK               : {len(found)}")
    print(f"  Missing                  : {len(missing)}")

    if missing:
        print(f"\n  [!] Missing required variable(s):")
        for m in missing:
            print(f"      - {m}")

    if extra:
        print(f"\n  [*] Extra variable(s) in .env (not in required set):")
        for e in extra:
            print(f"      - {e}")

    print("=" * 60)

    if missing:
        print(f"\nRESULT: FAIL – {len(missing)} required variable(s) not declared.")
        return 1 if args.strict else 0
    else:
        print("\nRESULT: PASS – All required variables are declared.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
