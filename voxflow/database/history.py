"""Transcription history repository backed by SQLite."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from voxflow.database.database import Database


@dataclass
class HistoryEntry:
    """Single saved dictation entry."""

    id: int
    original_text: str
    corrected_text: str
    language: str
    correction_mode: str
    context_mode: str
    word_count: int
    duration_ms: int
    model_key: str
    target_app: str
    inserted: bool
    created_at: str


class HistoryStore:
    """CRUD, search, stats, and export operations for transcription history."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_entry(row) -> HistoryEntry:
        return HistoryEntry(
            id=int(row["id"]),
            original_text=str(row["original_text"]),
            corrected_text=str(row["corrected_text"]),
            language=str(row["language"]),
            correction_mode=str(row["correction_mode"]),
            context_mode=str(row["context_mode"]),
            word_count=int(row["word_count"]),
            duration_ms=int(row["duration_ms"]),
            model_key=str(row["model_key"]),
            target_app=str(row["target_app"]),
            inserted=bool(row["inserted"]),
            created_at=str(row["created_at"]),
        )

    def add(
        self,
        original_text: str,
        corrected_text: str,
        language: str = "auto",
        correction_mode: str = "smart",
        context_mode: str = "general",
        duration_ms: int = 0,
        model_key: str = "",
        target_app: str = "",
        inserted: bool = False,
    ) -> int:
        words = len(corrected_text.split()) if corrected_text.strip() else 0
        with self._db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO history (
                    original_text, corrected_text, language, correction_mode,
                    context_mode, word_count, duration_ms, model_key, target_app, inserted
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    original_text,
                    corrected_text,
                    language,
                    correction_mode,
                    context_mode,
                    words,
                    max(0, int(duration_ms)),
                    model_key,
                    target_app,
                    1 if inserted else 0,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list_entries(self, query: str = "", limit: int = 200, offset: int = 0) -> List[HistoryEntry]:
        q = query.strip()
        with self._db.connection() as conn:
            if q:
                like = f"%{q}%"
                rows = conn.execute(
                    """
                    SELECT * FROM history
                    WHERE corrected_text LIKE ? OR original_text LIKE ? OR target_app LIKE ?
                    ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    (like, like, like, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM history ORDER BY id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def get(self, entry_id: int) -> Optional[HistoryEntry]:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM history WHERE id = ?", (entry_id,)).fetchone()
        return self._row_to_entry(row) if row else None

    def get_latest(self) -> Optional[HistoryEntry]:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
        return self._row_to_entry(row) if row else None

    def update_text(
        self,
        entry_id: int,
        corrected_text: str,
        correction_mode: Optional[str] = None,
        context_mode: Optional[str] = None,
    ) -> None:
        words = len(corrected_text.split()) if corrected_text.strip() else 0
        with self._db.connection() as conn:
            if correction_mode is not None and context_mode is not None:
                conn.execute(
                    """
                    UPDATE history
                    SET corrected_text = ?, word_count = ?, correction_mode = ?, context_mode = ?
                    WHERE id = ?
                    """,
                    (corrected_text, words, correction_mode, context_mode, entry_id),
                )
            else:
                conn.execute(
                    "UPDATE history SET corrected_text = ?, word_count = ? WHERE id = ?",
                    (corrected_text, words, entry_id),
                )
            conn.commit()

    def mark_inserted(self, entry_id: int, inserted: bool = True) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE history SET inserted = ? WHERE id = ?",
                (1 if inserted else 0, entry_id),
            )
            conn.commit()

    def delete(self, entry_id: int) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))
            conn.commit()

    def clear_all(self) -> int:
        with self._db.connection() as conn:
            cur = conn.execute("DELETE FROM history")
            conn.commit()
            return int(cur.rowcount)

    def prune_older_than_days(self, days: int) -> int:
        if days <= 0:
            return 0
        with self._db.connection() as conn:
            cur = conn.execute(
                "DELETE FROM history WHERE datetime(created_at) < datetime('now', 'localtime', ?)",
                (f"-{int(days)} days",),
            )
            conn.commit()
            return int(cur.rowcount)

    def get_stats(self) -> dict[str, int]:
        """Return real aggregate stats from SQLite."""
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_entries,
                    COALESCE(SUM(word_count), 0) AS total_words,
                    COALESCE(SUM(duration_ms), 0) AS total_duration_ms
                FROM history
                """
            ).fetchone()
            today_row = conn.execute(
                """
                SELECT COALESCE(SUM(word_count), 0) AS today_words
                FROM history
                WHERE date(created_at) = date('now', 'localtime')
                """
            ).fetchone()
        return {
            "total_entries": int(row["total_entries"]) if row else 0,
            "total_words": int(row["total_words"]) if row else 0,
            "total_duration_ms": int(row["total_duration_ms"]) if row else 0,
            "today_words": int(today_row["today_words"]) if today_row else 0,
        }

    def export_to_file(self, path: Path, fmt: str = "txt") -> int:
        """Export all history entries to txt, csv, or json."""
        entries = self.list_entries(limit=100000)
        fmt = fmt.lower().lstrip(".")
        if fmt == "json":
            payload = [
                {
                    "id": e.id,
                    "created_at": e.created_at,
                    "language": e.language,
                    "correction_mode": e.correction_mode,
                    "context_mode": e.context_mode,
                    "word_count": e.word_count,
                    "duration_ms": e.duration_ms,
                    "target_app": e.target_app,
                    "original_text": e.original_text,
                    "corrected_text": e.corrected_text,
                }
                for e in entries
            ]
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        elif fmt == "csv":
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(
                    [
                        "ID",
                        "Created At",
                        "Language",
                        "Mode",
                        "Context",
                        "Words",
                        "Duration (ms)",
                        "Target App",
                        "Original",
                        "Corrected",
                    ]
                )
                for e in entries:
                    writer.writerow(
                        [
                            e.id,
                            e.created_at,
                            e.language,
                            e.correction_mode,
                            e.context_mode,
                            e.word_count,
                            e.duration_ms,
                            e.target_app,
                            e.original_text,
                            e.corrected_text,
                        ]
                    )
        else:
            lines: List[str] = []
            for e in entries:
                lines.append(
                    f"[{e.created_at}] ({e.language} | {e.correction_mode} | {e.word_count} words)\n"
                    f"{e.corrected_text}\n"
                )
            path.write_text("\n".join(lines), encoding="utf-8")
        return len(entries)

