"""写操作确认的持久化存储。

pending_confirmation 必须跨进程/重启存活；confirm 用原子 claim 保证重复确认
不会重复执行。超时由服务层转人工。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path


def _default_path() -> Path:
    base = Path(os.getenv("CS_DATA_DIR", "data/mock"))
    return Path(os.getenv("CS_CONFIRM_DB", base / "pending_confirmation.db"))


class PendingConfirmationStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else _default_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_confirmation (
                    confirmation_id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    tool TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    status TEXT NOT NULL,
                    result TEXT NOT NULL DEFAULT '',
                    UNIQUE(customer_id, session_id)
                )
                """
            )
            self.conn.commit()

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        payload = dict(row)
        try:
            payload["arguments"] = json.loads(payload.pop("arguments_json") or "{}")
        except ValueError:
            payload["arguments"] = {}
        payload["expired"] = (
            payload.get("status") == "pending"
            and float(payload.get("expires_at") or 0) <= time.time()
        )
        return payload

    def save(
        self,
        customer_id: str,
        session_id: str,
        tool: str,
        arguments: dict,
        ttl_s: float = 120.0,
        reason: str = "",
    ) -> dict:
        now = time.time()
        with self._lock:
            existing = self.conn.execute(
                "SELECT * FROM pending_confirmation WHERE customer_id=? AND session_id=?",
                (customer_id, session_id),
            ).fetchone()
            if existing is not None:
                record = self._row(existing)
                if (
                    record
                    and record["status"] == "pending"
                    and float(record["expires_at"]) > now
                ):
                    return record
                self.conn.execute(
                    "DELETE FROM pending_confirmation WHERE customer_id=? AND session_id=?",
                    (customer_id, session_id),
                )
            confirmation_id = f"cfm_{uuid.uuid4().hex[:16]}"
            expires_at = now + max(0.0, float(ttl_s))
            self.conn.execute(
                """
                INSERT INTO pending_confirmation
                (confirmation_id, customer_id, session_id, tool, arguments_json,
                 created_at, expires_at, status, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', '')
                """,
                (
                    confirmation_id,
                    customer_id,
                    session_id,
                    tool,
                    json.dumps(arguments or {}, ensure_ascii=False, sort_keys=True),
                    now,
                    expires_at,
                ),
            )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM pending_confirmation WHERE confirmation_id=?",
                (confirmation_id,),
            ).fetchone()
            record = self._row(row) or {}
            record["reason"] = reason
            return record

    def load(self, customer_id: str, session_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM pending_confirmation WHERE customer_id=? AND session_id=?",
                (customer_id, session_id),
            ).fetchone()
            record = self._row(row)
            if record is None:
                return None
            if record["status"] == "pending" and record["expired"]:
                self.conn.execute(
                    "UPDATE pending_confirmation SET status='expired' WHERE confirmation_id=?",
                    (record["confirmation_id"],),
                )
                self.conn.commit()
                record["status"] = "expired"
            return record

    def claim(self, customer_id: str, session_id: str) -> dict | None:
        """原子抢占 pending；重复 confirm 只有一个能拿到。"""
        now = time.time()
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM pending_confirmation WHERE customer_id=? AND session_id=?",
                (customer_id, session_id),
            ).fetchone()
            record = self._row(row)
            if record is None or record["status"] != "pending":
                return None
            if float(record["expires_at"]) <= now:
                self.conn.execute(
                    "UPDATE pending_confirmation SET status='expired' WHERE confirmation_id=?",
                    (record["confirmation_id"],),
                )
                self.conn.commit()
                record["status"] = "expired"
                record["expired"] = True
                return record
            cursor = self.conn.execute(
                """
                UPDATE pending_confirmation
                SET status='executing'
                WHERE confirmation_id=? AND status='pending'
                """,
                (record["confirmation_id"],),
            )
            self.conn.commit()
            if cursor.rowcount != 1:
                return None
            record["status"] = "executing"
            return record

    def finish(self, confirmation_id: str, status: str, result: str = "") -> None:
        with self._lock:
            self.conn.execute(
                """
                UPDATE pending_confirmation
                SET status=?, result=?
                WHERE confirmation_id=?
                """,
                (status, str(result)[:2000], confirmation_id),
            )
            self.conn.commit()

    def cancel(self, customer_id: str, session_id: str) -> dict | None:
        with self._lock:
            record = self.load(customer_id, session_id)
            if record is None:
                return None
            self.conn.execute(
                "UPDATE pending_confirmation SET status='cancelled' WHERE confirmation_id=?",
                (record["confirmation_id"],),
            )
            self.conn.commit()
            record["status"] = "cancelled"
            return record

    def count_pending(self) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS n FROM pending_confirmation WHERE status='pending'"
            ).fetchone()
            return int(row["n"] if row else 0)
