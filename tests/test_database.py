"""Tests for SQLite database, settings, history CRUD/export, and vocabulary store."""

from pathlib import Path

from voxflow.database.database import Database
from voxflow.database.history import HistoryStore
from voxflow.database.settings import SettingsStore
from voxflow.database.vocabulary_store import VocabularyStore


def test_settings_persistence(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    try:
        s1 = SettingsStore(db)
        assert s1.get("selected_model") == "base"
        s1.set("selected_model", "small")
        s1.set("language", "hi")

        s2 = SettingsStore(db)
        assert s2.get("selected_model") == "small"
        assert s2.get("language") == "hi"
    finally:
        db.close()


def test_history_crud_search_stats_export(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    try:
        hist = HistoryStore(db)
        e1 = hist.add("um hello world", "Hello world.", language="en", duration_ms=1500, target_app="notepad.exe", inserted=True)
        e2 = hist.add("react js app", "React.js app.", language="en", duration_ms=2000, target_app="Code.exe", inserted=True)
        assert e1 > 0 and e2 > e1

        stats = hist.get_stats()
        assert stats["total_entries"] == 2
        assert stats["total_words"] == 4
        assert stats["total_duration_ms"] == 3500

        matches = hist.list_entries(query="React.js")
        assert len(matches) == 1
        assert matches[0].target_app == "Code.exe"

        hist.update_text(e1, "Hello wonderful world.")
        assert hist.get(e1).word_count == 3

        out_json = tmp_path / "export.json"
        out_csv = tmp_path / "export.csv"
        out_txt = tmp_path / "export.txt"
        assert hist.export_to_file(out_json, "json") == 2
        assert hist.export_to_file(out_csv, "csv") == 2
        assert hist.export_to_file(out_txt, "txt") == 2
        assert out_json.exists() and "React.js" in out_json.read_text(encoding="utf-8")
        assert out_csv.exists() and out_txt.exists()

        hist.delete(e1)
        assert hist.get_stats()["total_entries"] == 1
        assert hist.clear_all() == 1
        assert hist.get_stats()["total_entries"] == 0
    finally:
        db.close()


def test_vocabulary_crud_and_export_import(tmp_path: Path):
    db = Database(tmp_path / "test.db")
    try:
        v = VocabularyStore(db)
        initial = v.list_all()
        assert len(initial) > 0  # seeded defaults

        eid = v.upsert("my project", "VoxFlow Pro", category="product", notes="Demo")
        assert eid > 0
        assert any(e.replacement == "VoxFlow Pro" for e in v.list_all(query="VoxFlow Pro"))

        exp = tmp_path / "vocab.json"
        count = v.export_to_file(exp)
        assert count == len(v.list_all())

        v.delete(eid)
        assert not any(e.replacement == "VoxFlow Pro" for e in v.list_all())

        imported = v.import_from_file(exp)
        assert imported >= 1
        assert any(e.replacement == "VoxFlow Pro" for e in v.list_all())
    finally:
        db.close()

