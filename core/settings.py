"""Per-module settings stored as JSON values."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from core.db import get_db


def get_setting(module: str, key: str, default: Any = None, conn: sqlite3.Connection | None = None) -> Any:
    conn = conn or get_db()
    row = conn.execute(
        "SELECT value FROM settings WHERE module = ? AND key = ?", (module, key)
    ).fetchone()
    return default if row is None else json.loads(row["value"])


def set_setting(module: str, key: str, value: Any, conn: sqlite3.Connection | None = None) -> None:
    conn = conn or get_db()
    conn.execute(
        "INSERT INTO settings (module, key, value) VALUES (?, ?, ?)"
        " ON CONFLICT(module, key) DO UPDATE SET value = excluded.value",
        (module, key, json.dumps(value)),
    )
    conn.commit()
