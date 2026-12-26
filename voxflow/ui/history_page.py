"""Transcription History page: search, edit, copy, reprocess, export, and clear."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from voxflow.core.constants import CORRECTION_MODES
from voxflow.database.history import HistoryEntry
from voxflow.ui.widgets import make_card, make_page_header


class HistoryPage(QWidget):
    """Full SQLite history browser with edit, reprocess, copy, export, and privacy controls."""

    copy_text_requested = Signal(str)
    history_changed = Signal()

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._entries: list[HistoryEntry] = []
        self._selected: HistoryEntry | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(12)

        lay.addWidget(
            make_page_header(
                "Transcription History",
                "Stored locally in SQLite. Audio recordings are never permanently saved by default.",
            )
        )

        # Toolbar
        tb = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search transcriptions or target apps…")
        self._search.textChanged.connect(self.refresh)
        exp_btn = QPushButton("Export")
        exp_btn.clicked.connect(self._export)
        clear_btn = QPushButton("Clear All")
        clear_btn.setObjectName("DangerButton")
        clear_btn.clicked.connect(self._clear_all)
        tb.addWidget(self._search, 1)
        tb.addWidget(exp_btn)
        tb.addWidget(clear_btn)
        lay.addLayout(tb)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Table card
        t_card, t_lay = make_card(padding=10)
        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["Date / Time", "Target App", "Mode", "Words", "Transcription"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.itemSelectionChanged.connect(self._on_select)
        t_lay.addWidget(self._table)
        splitter.addWidget(t_card)

        # Detail / edit / reprocess pane
        d_card, d_lay = make_card(padding=14)
        self._meta_lbl = QLabel("Select an entry to view, edit, copy, or reprocess.")
        self._meta_lbl.setObjectName("MutedText")
        d_lay.addWidget(self._meta_lbl)

        cols = QHBoxLayout()
        orig_col = QVBoxLayout()
        orig_col.addWidget(QLabel("Original Transcription"))
        self._orig_edit = QPlainTextEdit()
        self._orig_edit.setReadOnly(True)
        self._orig_edit.setMaximumHeight(110)
        orig_col.addWidget(self._orig_edit)

        corr_col = QVBoxLayout()
        corr_col.addWidget(QLabel("Corrected Text (editable)"))
        self._corr_edit = QPlainTextEdit()
        self._corr_edit.setMaximumHeight(110)
        corr_col.addWidget(self._corr_edit)

        cols.addLayout(orig_col, 1)
        cols.addLayout(corr_col, 1)
        d_lay.addLayout(cols)

        btns = QHBoxLayout()
        self._reproc_mode = QComboBox()
        for key, label, _ in CORRECTION_MODES:
            self._reproc_mode.addItem(label, key)
        reproc_btn = QPushButton("Reprocess")
        reproc_btn.clicked.connect(self._reprocess)
        save_btn = QPushButton("Save Edit")
        save_btn.clicked.connect(self._save_edit)
        copy_btn = QPushButton("Copy Text")
        copy_btn.setObjectName("PrimaryButton")
        copy_btn.clicked.connect(self._copy_selected)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_selected)

        btns.addWidget(QLabel("Mode:"))
        btns.addWidget(self._reproc_mode)
        btns.addWidget(reproc_btn)
        btns.addStretch(1)
        btns.addWidget(save_btn)
        btns.addWidget(copy_btn)
        btns.addWidget(del_btn)
        d_lay.addLayout(btns)
        splitter.addWidget(d_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        lay.addWidget(splitter, 1)

    def refresh(self) -> None:
        query = self._search.text().strip()
        self._entries = self._ctrl.history.list_entries(query=query, limit=300)
        self._table.setRowCount(len(self._entries))
        for r, e in enumerate(self._entries):
            self._table.setItem(r, 0, QTableWidgetItem(e.created_at))
            self._table.setItem(r, 1, QTableWidgetItem(e.target_app or "—"))
            self._table.setItem(r, 2, QTableWidgetItem(e.correction_mode.title()))
            self._table.setItem(r, 3, QTableWidgetItem(str(e.word_count)))
            snippet = e.corrected_text.replace("\n", " ")
            if len(snippet) > 100:
                snippet = snippet[:97] + "…"
            self._table.setItem(r, 4, QTableWidgetItem(snippet))
        if not self._entries:
            self._selected = None
            self._orig_edit.clear()
            self._corr_edit.clear()
            self._meta_lbl.setText("No transcriptions found yet." if not query else f"No results matching '{query}'.")

    def _on_select(self) -> None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._entries):
            e = self._entries[idx]
            self._selected = e
            self._meta_lbl.setText(
                f"{e.created_at}  •  Lang: {e.language}  •  Mode: {e.correction_mode} ({e.context_mode})  •  "
                f"Duration: {e.duration_ms / 1000.0:.1f}s  •  Model: {e.model_key or '—'}"
            )
            self._orig_edit.setPlainText(e.original_text)
            self._corr_edit.setPlainText(e.corrected_text)

    def _save_edit(self) -> None:
        if not self._selected:
            return
        new_text = self._corr_edit.toPlainText().strip()
        self._ctrl.history.update_text(self._selected.id, new_text)
        self.refresh()
        self.history_changed.emit()

    def _reprocess(self) -> None:
        if not self._selected:
            return
        mode = str(self._reproc_mode.currentData() or "smart")
        updated = self._ctrl.reprocess_entry(self._selected.id, mode=mode)
        if updated is not None:
            self._corr_edit.setPlainText(updated)
            self.refresh()
            self.history_changed.emit()

    def _copy_selected(self) -> None:
        txt = self._corr_edit.toPlainText().strip()
        if txt:
            self.copy_text_requested.emit(txt)

    def _delete_selected(self) -> None:
        if not self._selected:
            return
        self._ctrl.history.delete(self._selected.id)
        self._selected = None
        self.refresh()
        self.history_changed.emit()

    def _clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear All History",
            "Permanently delete ALL saved transcriptions from the local database?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._ctrl.history.clear_all()
            self.refresh()
            self.history_changed.emit()

    def _export(self) -> None:
        path_str, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export Transcription History",
            "voxflow-history.txt",
            "Text (*.txt);;CSV (*.csv);;JSON (*.json)",
        )
        if not path_str:
            return
        p = Path(path_str)
        fmt = p.suffix.lstrip(".") or ("csv" if "CSV" in selected_filter else "json" if "JSON" in selected_filter else "txt")
        try:
            count = self._ctrl.history.export_to_file(p, fmt=fmt)
            QMessageBox.information(self, "Export Complete", f"Exported {count} entries to:\n{p}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))

