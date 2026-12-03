"""Lightweight SQLite caller memory so Taisho remembers returning callers across phone calls."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

DB_PATH = os.getenv("MEMORY_DB_PATH", "koubako_memory.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS callers (
                phone TEXT PRIMARY KEY,
                visit_count INTEGER NOT NULL DEFAULT 0,
                affection INTEGER NOT NULL DEFAULT 15,
                last_yardstick TEXT NOT NULL DEFAULT 'Territory',
                last_summary TEXT NOT NULL DEFAULT '',
                prescriptions_sent INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def get_or_create_caller(phone: str) -> dict[str, Any]:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    safe_phone = phone or "anonymous"
    with _connect() as conn:
        row = conn.execute("SELECT * FROM callers WHERE phone = ?", (safe_phone,)).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO callers (phone, visit_count, affection, last_yardstick, last_summary, prescriptions_sent, updated_at)
                VALUES (?, 1, 15, 'Territory', '', 0, ?)
                """,
                (safe_phone, now),
            )
            conn.commit()
            return {
                "phone": safe_phone,
                "visit_count": 1,
                "affection": 15,
                "last_yardstick": "Territory",
                "last_summary": "",
                "prescriptions_sent": 0,
                "is_returning": False,
            }

        new_visits = int(row["visit_count"]) + 1
        conn.execute(
            "UPDATE callers SET visit_count = ?, updated_at = ? WHERE phone = ?",
            (new_visits, now, safe_phone),
        )
        conn.commit()
        return {
            "phone": safe_phone,
            "visit_count": new_visits,
            "affection": int(row["affection"]),
            "last_yardstick": row["last_yardstick"],
            "last_summary": row["last_summary"],
            "prescriptions_sent": int(row["prescriptions_sent"]),
            "is_returning": True,
        }


def update_caller_state(
    phone: str,
    affection: int,
    last_yardstick: str,
    last_summary: str,
    increment_prescription: bool = False,
) -> None:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    safe_phone = phone or "anonymous"
    clamped = max(0, min(100, int(affection)))
    with _connect() as conn:
        if increment_prescription:
            conn.execute(
                """
                UPDATE callers
                SET affection = ?, last_yardstick = ?, last_summary = ?,
                    prescriptions_sent = prescriptions_sent + 1, updated_at = ?
                WHERE phone = ?
                """,
                (clamped, last_yardstick, last_summary[:240], now, safe_phone),
            )
        else:
            conn.execute(
                """
                UPDATE callers
                SET affection = ?, last_yardstick = ?, last_summary = ?, updated_at = ?
                WHERE phone = ?
                """,
                (clamped, last_yardstick, last_summary[:240], now, safe_phone),
            )
        conn.commit()
