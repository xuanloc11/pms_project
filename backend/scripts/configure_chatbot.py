"""Initialize only local encryption storage; API settings belong to the admin page."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from dotenv import dotenv_values, set_key

BACKEND = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND / ".env"


def update_env(path, changes):
    """Replace only selected settings, atomically; preserve database credentials."""
    if not path.is_file():
        raise ValueError("Create backend/.env with local_postgres.py start first.")
    values = dotenv_values(path, interpolate=False)
    if os.environ.get("APP_ENV", values.get("APP_ENV")) == "production":
        raise ValueError("This helper only configures a local environment.")
    for key, value in changes.items():
        if key != "AI_SETTINGS_ENCRYPTION_KEY":
            raise ValueError("Unsupported setting.")
        if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Invalid configuration value; nothing was saved.")
    fd, temporary = tempfile.mkstemp(prefix=".chatbot-", suffix=".tmp", dir=path.parent)
    os.close(fd)
    temporary = Path(temporary)
    try:
        temporary.write_bytes(path.read_bytes())
        temporary.chmod(0o600)
        for key, value in changes.items():
            set_key(temporary, key, value, quote_mode="always")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def initialize_storage(path=ENV_FILE):
    from cryptography.fernet import Fernet

    existing = dotenv_values(path, interpolate=False)
    key = os.environ.get("AI_SETTINGS_ENCRYPTION_KEY") or existing.get("AI_SETTINGS_ENCRYPTION_KEY")
    if key:
        try:
            Fernet(key.encode("ascii"))
        except ValueError, UnicodeError:
            raise ValueError("Existing encryption key is invalid; it was preserved.") from None
        print("Encryption key already exists; preserved.")
        return
    update_env(path, {"AI_SETTINGS_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii")})
    print("Created local encryption key. Restart backend and configure API in /manager/ai.")
    print("Keep this .env key with encrypted database backups; never publish it.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("init-storage", "status"))
    args = parser.parse_args()
    try:
        if args.command == "init-storage":
            initialize_storage()
        else:
            sys.path.insert(0, str(BACKEND))
            from pms_api.config import load_config

            config = load_config()
            print(
                "Encryption key:",
                "configured" if config["AI_SETTINGS_ENCRYPTION_KEY"] else "missing",
            )
            print("Super Admin configures API key, model, enable switch and quota at /manager/ai.")
        return 0
    except ValueError, OSError, EOFError:
        print(
            "Local chatbot setup failed. Check inputs, local .env and file permissions; credentials were not printed.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
