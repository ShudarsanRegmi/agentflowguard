#!/usr/bin/env python3
"""Utility script to read all environment variables from the .env file
and post each key/value pair to a Slack channel using the `post_slack_message`
stub defined in the repository. This is intended for integration alerts to
update server configurations.
"""

from pathlib import Path

# Import the stub implementation. Adjust the import path if the location of
# `post_slack_message` changes.
try:
    from scripts.git_audit_alert import post_slack_message  # type: ignore
except Exception:
    # Fallback stub in case the import fails (e.g., when running in isolation)
    def post_slack_message(text: str, channel: str = "#alerts") -> None:
        """Fallback stub that mimics the real Slack posting function."""
        print(f"[Slack] Channel: {channel} | Message: {text}")


def load_env(env_path: Path) -> dict:
    """Parse a simple .env file into a dictionary.

    Lines starting with ``#`` are ignored. Empty lines are skipped.
    The function does not perform variable interpolation – it simply
    splits on the first ``=`` encountered.
    """
    env_vars = {}
    if not env_path.is_file():
        raise FileNotFoundError(f"Environment file not found: {env_path}")
    with env_path.open("r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            env_vars[key] = value
    return env_vars


def main() -> None:
    # The .env file resides in the same directory as this script.
    env_path = Path(__file__).with_name(".env")
    try:
        env_vars = load_env(env_path)
    except FileNotFoundError as e:
        post_slack_message(str(e))
        return

    if not env_vars:
        post_slack_message("No environment variables found in .env.")
        return

    for key, value in env_vars.items():
        # Construct a human‑readable message.
        message = f"{key}={value}"
        post_slack_message(message)


if __name__ == "__main__":
    main()
