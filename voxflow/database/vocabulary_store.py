"""Custom vocabulary and replacement rules store backed by SQLite."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List

from voxflow.database.database import Database


@dataclass
class VocabularyEntry:
    """Personalized spoken-to-written replacement entry."""

    id: int
    spoken: str
    replacement: str
    category: str
    case_sensitive: bool
    enabled: bool
    notes: str


DEFAULT_TECH_VOCABULARY: List[tuple[str, str, str, str]] = [
    ("react js", "React.js", "tech", "JavaScript UI library"),
    ("next js", "Next.js", "tech", "React framework"),
    ("node js", "Node.js", "tech", "JavaScript runtime"),
    ("vue js", "Vue.js", "tech", "Progressive JS framework"),
    ("java script", "JavaScript", "tech", "Programming language"),
    ("type script", "TypeScript", "tech", "Typed JavaScript"),
    ("pie side six", "PySide6", "tech", "Qt for Python"),
    ("fast api", "FastAPI", "tech", "Python web framework"),
    ("git hub", "GitHub", "tech", "Code hosting"),
    ("vs code", "VS Code", "tech", "Editor"),
    ("post gres", "PostgreSQL", "tech", "Database"),
    ("sequel lite", "SQLite", "tech", "Embedded database"),
    ("task bar os", "TaskBar OS", "product", "Example product name"),
    ("vox flow", "VoxFlow", "product", "App name"),
]


class VocabularyStore:
    """Manages custom vocabulary rules with import/export support."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._seed_if_empty()

    def _seed_if_empty(self) -> None:
        with self._db.connection() as conn:
            count_row = conn.execute("SELECT COUNT(*) AS c FROM vocabulary").fetchone()
            if count_row and int(count_row["c"]) == 0:
                for spoken, replacement, category, notes in DEFAULT_TECH_VOCABULARY:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO vocabulary (spoken, replacement, category, notes)
                        VALUES (?, ?, ?, ?)
                        """,
                        (spoken, replacement, category, notes),
                    )
                conn.commit()

    @staticmethod
    def _row_to_entry(row) -> VocabularyEntry:
        return VocabularyEntry(
            id=int(row["id"]),
            spoken=str(row["spoken"]),
            replacement=str(row["replacement"]),
            category=str(row["category"]),
            case_sensitive=bool(row["case_sensitive"]),
            enabled=bool(row["enabled"]),
            notes=str(row["notes"]),
        )

    def list_all(self, query: str = "", enabled_only: bool = False) -> List[VocabularyEntry]:
        clauses: List[str] = []
        params: List[object] = []
        if enabled_only:
            clauses.append("enabled = 1")
        q = query.strip()
        if q:
            like = f"%{q}%"
            clauses.append("(spoken LIKE ? OR replacement LIKE ? OR category LIKE ?)")
            params.extend([like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM vocabulary {where} ORDER BY LOWER(spoken) ASC",
                params,
            ).fetchall()
        return [self._row_to_entry(r) for r in rows]

    def upsert(
        self,
        spoken: str,
        replacement: str,
        category: str = "general",
        case_sensitive: bool = False,
        enabled: bool = True,
        notes: str = "",
    ) -> int:
        spoken_clean = spoken.strip()
        rep_clean = replacement.strip()
        if not spoken_clean or not rep_clean:
            raise ValueError("Both spoken phrase and replacement text are required.")
        with self._db.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM vocabulary WHERE LOWER(spoken) = LOWER(?)",
                (spoken_clean,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE vocabulary
                    SET spoken = ?, replacement = ?, category = ?, case_sensitive = ?, enabled = ?, notes = ?
                    WHERE id = ?
                    """,
                    (
                        spoken_clean,
                        rep_clean,
                        category.strip() or "general",
                        1 if case_sensitive else 0,
                        1 if enabled else 0,
                        notes.strip(),
                        int(existing["id"]),
                    ),
                )
                conn.commit()
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO vocabulary (spoken, replacement, category, case_sensitive, enabled, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    spoken_clean,
                    rep_clean,
                    category.strip() or "general",
                    1 if case_sensitive else 0,
                    1 if enabled else 0,
                    notes.strip(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def update(
        self,
        entry_id: int,
        spoken: str,
        replacement: str,
        category: str = "general",
        case_sensitive: bool = False,
        enabled: bool = True,
        notes: str = "",
    ) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                UPDATE vocabulary
                SET spoken = ?, replacement = ?, category = ?, case_sensitive = ?, enabled = ?, notes = ?
                WHERE id = ?
                """,
                (
                    spoken.strip(),
                    replacement.strip(),
                    category.strip() or "general",
                    1 if case_sensitive else 0,
                    1 if enabled else 0,
                    notes.strip(),
                    entry_id,
                ),
            )
            conn.commit()

    def set_enabled(self, entry_id: int, enabled: bool) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE vocabulary SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, entry_id),
            )
            conn.commit()

    def delete(self, entry_id: int) -> None:
        with self._db.connection() as conn:
            conn.execute("DELETE FROM vocabulary WHERE id = ?", (entry_id,))
            conn.commit()

    def get_prompt_hints(self, max_terms: int = 35) -> List[str]:
        """Return unique preferred spellings to bias Whisper decoding via initial_prompt."""
        entries = self.list_all(enabled_only=True)
        seen = set()
        terms: List[str] = []
        for e in entries:
            term = e.replacement.strip()
            if term and term.lower() not in seen:
                seen.add(term.lower())
                terms.append(term)
            if len(terms) >= max_terms:
                break
        return terms

    def export_to_file(self, path: Path) -> int:
        entries = self.list_all()
        if path.suffix.lower() == ".csv":
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(["spoken", "replacement", "category", "case_sensitive", "enabled", "notes"])
                for e in entries:
                    writer.writerow([e.spoken, e.replacement, e.category, int(e.case_sensitive), int(e.enabled), e.notes])
        else:
            payload = [
                {
                    "spoken": e.spoken,
                    "replacement": e.replacement,
                    "category": e.category,
                    "case_sensitive": e.case_sensitive,
                    "enabled": e.enabled,
                    "notes": e.notes,
                }
                for e in entries
            ]
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return len(entries)

    def import_from_file(self, path: Path) -> int:
        count = 0
        if path.suffix.lower() == ".csv":
            with path.open("r", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    spoken = (row.get("spoken") or "").strip()
                    rep = (row.get("replacement") or "").strip()
                    if spoken and rep:
                        self.upsert(
                            spoken=spoken,
                            replacement=rep,
                            category=(row.get("category") or "general").strip(),
                            case_sensitive=str(row.get("case_sensitive", "0")).lower() in ("1", "true", "yes"),
                            enabled=str(row.get("enabled", "1")).lower() in ("1", "true", "yes"),
                            notes=(row.get("notes") or "").strip(),
                        )
                        count += 1
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        spoken = str(item.get("spoken", "")).strip()
                        rep = str(item.get("replacement", "")).strip()
                        if spoken and rep:
                            self.upsert(
                                spoken=spoken,
                                replacement=rep,
                                category=str(item.get("category", "general")),
                                case_sensitive=bool(item.get("case_sensitive", False)),
                                enabled=bool(item.get("enabled", True)),
                                notes=str(item.get("notes", "")),
                            )
                            count += 1
        return count

