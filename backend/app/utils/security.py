"""Project-local pseudonymisation key and keyed hashing (HMAC-SHA-256)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from app import config


def load_key() -> bytes:
    """Return the local key, creating it (mode 0600) on first use. Never leaves the backend."""
    if not config.KEY_PATH.exists():
        config.RUNTIME.mkdir(parents=True, exist_ok=True)
        fd = os.open(config.KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(secrets.token_bytes(32))
    return config.KEY_PATH.read_bytes()


def keyed_hash(*parts: str) -> str:
    return hmac.new(load_key(), "\x1f".join(parts).encode(), hashlib.sha256).hexdigest()


def date_offset(token: str) -> int:
    """A stable non-zero day offset in [-MAX, +MAX] derived from the identity token."""
    n = int(keyed_hash("date-shift", token)[:8], 16) % (2 * config.DATE_SHIFT_MAX_DAYS)
    n -= config.DATE_SHIFT_MAX_DAYS
    return n if n < 0 else n + 1
