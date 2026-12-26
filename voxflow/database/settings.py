"""Persistent key-value settings store backed by SQLite."""

from __future__ import annotations

import copy
import json
import logging
import threading
from typing import Any, Callable, Dict, List

from voxflow.core.constants import DEFAULT_SETTINGS
from voxflow.database.database import Database

logger = logging.getLogger("voxflow.settings")


class SettingsStore:
    """In-memory cached settings backed by SQLite with change notifications."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._cache: Dict[str, Any] = copy.deepcopy(DEFAULT_SETTINGS)
        self._listeners: List[Callable[[str, Any], None]] = []
        self._load_all()

    def _load_all(self) -> None:
        with self._db.connection() as conn:
            rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
        with self._lock:
            for row in rows:
                key = str(row["key"])
                try:
                    val = json.loads(row["value_json"])
                except (ValueError, TypeError):
                    continue
                if key == "shortcuts" and isinstance(val, dict):
                    merged = dict(DEFAULT_SETTINGS["shortcuts"])  # type: ignore[arg-type]
                    merged.update({str(k): str(v) for k, v in val.items()})
                    self._cache["shortcuts"] = merged
                else:
                    self._cache[key] = val

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._cache:
                val = self._cache[key]
                return copy.deepcopy(val) if isinstance(val, (dict, list)) else val
            return copy.deepcopy(DEFAULT_SETTINGS.get(key, default))

    def set(self, key: str, value: Any, notify: bool = True) -> None:
        encoded = json.dumps(value)
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at)
                VALUES (?, ?, datetime('now', 'localtime'))
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, encoded),
            )
            conn.commit()
        with self._lock:
            self._cache[key] = copy.deepcopy(value)
            listeners = list(self._listeners)
        if notify:
            for cb in listeners:
                try:
                    cb(key, copy.deepcopy(value))
                except Exception as exc:
                    logger.debug("Settings listener error for %s: %s", key, exc)

    def update_many(self, mapping: Dict[str, Any], notify: bool = True) -> None:
        with self._db.connection() as conn:
            for k, v in mapping.items():
                conn.execute(
                    """
                    INSERT INTO settings (key, value_json, updated_at)
                    VALUES (?, ?, datetime('now', 'localtime'))
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (k, json.dumps(v)),
                )
            conn.commit()
        with self._lock:
            for k, v in mapping.items():
                self._cache[k] = copy.deepcopy(v)
            listeners = list(self._listeners)
        if notify:
            for k, v in mapping.items():
                for cb in listeners:
                    try:
                        cb(k, copy.deepcopy(v))
                    except Exception as exc:
                        logger.debug("Settings listener error for %s: %s", k, exc)

    def all(self) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._cache)

    def reset_defaults(self) -> None:
        defaults = copy.deepcopy(DEFAULT_SETTINGS)
        self.update_many(defaults, notify=True)

    def subscribe(self, callback: Callable[[str, Any], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[str, Any], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

