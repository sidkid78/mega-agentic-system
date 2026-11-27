"""Persist task records to Supabase so they survive server restarts.

Render's free plan restarts the backend on every deploy and after idling, and
`task_store` in api_server.py lives in memory, so finished results used to
vanish from the UI. This mirrors each record into the `public.mega_tasks` table
(one jsonb row per task) through Supabase's REST API.

- Enabled only when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (or
  SUPABASE_SECRET_KEY) are set; otherwise every call is a no-op and the app
  behaves exactly as before (memory only).
- Writes never block a request or an agent: `save()` snapshots the record and
  hands it to one background thread, which keeps only the newest snapshot per
  task and upserts it.
- A record saved while running by an earlier server process is orphaned: that
  process is gone, so `load()` reports it as failed instead of "running" forever.

The table is RLS-enabled with no policies and no anon/authenticated grants, so
only the service key used here can read or write it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

TABLE = "mega_tasks"
#: Identifies this server process, to spot tasks orphaned by a restart.
INSTANCE_ID = uuid.uuid4().hex
RESTART_ERROR = (
    "The server restarted while this task was running (Render restarts on deploys "
    "and after idling), so it did not finish. Run it again."
)
_ACTIVE = {"pending", "running"}


def _status(record: Dict[str, Any]) -> str:
    status = record.get("status")
    return getattr(status, "value", status) or "pending"


class TaskPersistence:
    def __init__(self) -> None:
        url = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_SECRET_KEY") or ""
        self.enabled = bool(url and key)
        self._endpoint = f"{url}/rest/v1/{TABLE}"
        self._headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._cond = threading.Condition()
        if self.enabled:
            threading.Thread(target=self._writer, name="task-persistence", daemon=True).start()
            logger.info("Task persistence: Supabase table %s", TABLE)
        else:
            logger.info("Task persistence off (set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY to enable)")

    # ── writes ──────────────────────────────────────────────────────────────

    def save(self, task_id: str, record: Dict[str, Any], kind: str = "task") -> None:
        """Queue the record's current state for upsert. Never raises."""
        if not self.enabled:
            return
        try:
            # Serialize now: the live dict keeps changing while agents run.
            row = {
                "task_id": task_id,
                "status": _status(record),
                "kind": kind,
                "instance_id": INSTANCE_ID,
                "created_at": record.get("created_at"),
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "record": json.loads(json.dumps(record, default=_json_default)),
            }
        except Exception as exc:
            logger.warning("Task %s not persisted (unserializable): %s", task_id, exc)
            return
        with self._cond:
            self._pending[task_id] = row
            self._cond.notify()

    def flush(self, timeout: float = 10.0) -> None:
        """Wait until queued writes are sent (used at shutdown and in tests)."""
        if not self.enabled:
            return
        with self._cond:
            self._cond.wait_for(lambda: not self._pending and not self._busy, timeout=timeout)

    _busy = False

    def _writer(self) -> None:
        with httpx.Client(timeout=15.0) as client:
            while True:
                with self._cond:
                    self._cond.wait_for(lambda: bool(self._pending))
                    rows = list(self._pending.values())
                    self._pending.clear()
                    self._busy = True
                try:
                    resp = client.post(
                        self._endpoint,
                        headers={**self._headers, "Prefer": "resolution=merge-duplicates,return=minimal"},
                        params={"on_conflict": "task_id"},
                        json=rows,
                    )
                    if resp.status_code >= 300:
                        logger.warning("Task persistence write failed (%s): %s", resp.status_code, resp.text[:300])
                except Exception as exc:
                    logger.warning("Task persistence write failed: %s", exc)
                finally:
                    with self._cond:
                        self._busy = False
                        self._cond.notify_all()

    # ── reads ───────────────────────────────────────────────────────────────

    def load(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Fetch one record, or None if missing or persistence is off."""
        if not self.enabled:
            return None
        try:
            resp = httpx.get(
                self._endpoint,
                headers=self._headers,
                params={"task_id": f"eq.{task_id}", "select": "record,instance_id"},
                timeout=10.0,
            )
            resp.raise_for_status()
            rows = resp.json()
        except Exception as exc:
            logger.warning("Task %s load failed: %s", task_id, exc)
            return None
        return self._revive(task_id, rows[0]) if rows else None

    def list(self, limit: int, offset: int) -> Optional[List[Dict[str, Any]]]:
        """Newest-first records, or None if persistence is off or unreachable."""
        if not self.enabled:
            return None
        try:
            resp = httpx.get(
                self._endpoint,
                headers=self._headers,
                params={
                    "select": "task_id,record,instance_id",
                    "order": "created_at.desc",
                    "limit": str(limit),
                    "offset": str(offset),
                },
                timeout=10.0,
            )
            resp.raise_for_status()
            return [self._revive(r["task_id"], r) for r in resp.json()]
        except Exception as exc:
            logger.warning("Task list load failed: %s", exc)
            return None

    def _revive(self, task_id: str, row: Dict[str, Any]) -> Dict[str, Any]:
        record = row.get("record") or {}
        if _status(record) in _ACTIVE and row.get("instance_id") != INSTANCE_ID:
            record = {
                **record,
                "status": "failed",
                "error": record.get("error") or RESTART_ERROR,
                "completed_at": record.get("completed_at") or datetime.now().isoformat(),
            }
            self.save(task_id, record)
        return record


def _json_default(value: Any) -> Any:
    if hasattr(value, "value"):  # Enums such as ExecutionStatus
        return value.value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return str(value)


task_persistence = TaskPersistence()
