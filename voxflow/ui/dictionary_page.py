"""Custom Dictionary & Vocabulary replacement rules page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from voxflow.database.vocabulary_store import VocabularyEntry
from voxflow.ui.widgets import make_card, make_page_header


class _VocabDialog(QDialog):
    def __init__(self, entry: VocabularyEntry | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Vocabulary Entry" if entry else "Add Vocabulary Entry")
        self.setMinimumWidth(390)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)

        form = QFormLayout()
        self.spoken = QLineEdit(entry.spoken if entry else "")
        self.spoken.setPlaceholderText("e.g. react js")
        self.replacement = QLineEdit(entry.replacement if entry else "")
        self.replacement.setPlaceholderText("e.g. React.js")
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(["tech", "product", "name", "company", "abbreviation", "general"])
        if entry:
            self.category.setCurrentText(entry.category)
        self.notes = QLineEdit(entry.notes if entry else "")
        self.notes.setPlaceholderText("Optional note")
        self.case_sensitive = QCheckBox("Case-sensitive match")
        self.case_sensitive.setChecked(entry.case_sensitive if entry else False)
        self.enabled = QCheckBox("Enabled")
        self.enabled.setChecked(entry.enabled if entry else True)

        form.addRow("Spoken Phrase:", self.spoken)
        form.addRow("Output Text:", self.replacement)
        form.addRow("Category:", self.category)
        form.addRow("Notes:", self.notes)
        form.addRow("", self.case_sensitive)
        form.addRow("", self.enabled)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._validate_accept)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

    def _validate_accept(self) -> None:
        if not self.spoken.text().strip() or not self.replacement.text().strip():
            QMessageBox.warning(self, "Missing Fields", "Both Spoken Phrase and Output Text are required.")
            return
        self.accept()


class DictionaryPage(QWidget):
    """CRUD, search, import, and export for custom vocabulary rules."""

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._entries: list[VocabularyEntry] = []
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        lay.addWidget(
            make_page_header(
                "Custom Dictionary",
                "Teach VoxFlow your names, project names, abbreviations, and technical replacement rules.",
            )
        )

        toolbar = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search spoken phrase, replacement, or category…")
        self._search.textChanged.connect(self.refresh)
        add_btn = QPushButton("+ Add Entry")
        add_btn.setObjectName("PrimaryButton")
        add_btn.clicked.connect(self._add_entry)
        imp_btn = QPushButton("Import")
        imp_btn.clicked.connect(self._import)
        exp_btn = QPushButton("Export")
        exp_btn.clicked.connect(self._export)
        toolbar.addWidget(self._search, 1)
        toolbar.addWidget(add_btn)
        toolbar.addWidget(imp_btn)
        toolbar.addWidget(exp_btn)
        lay.addLayout(toolbar)

        card, card_lay = make_card(padding=12)
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["Active", "Spoken", "Output", "Category", "Notes", "Actions"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        card_lay.addWidget(self._table)

        self._count_lbl = QLabel("")
        self._count_lbl.setObjectName("MutedText")
        card_lay.addWidget(self._count_lbl)
        lay.addWidget(card, 1)

    def refresh(self) -> None:
        query = self._search.text().strip()
        self._entries = self._ctrl.vocabulary.list_all(query=query)
        self._table.setRowCount(len(self._entries))
        for r, e in enumerate(self._entries):
            chk = QCheckBox()
            chk.setChecked(e.enabled)
            chk.toggled.connect(lambda v, eid=e.id: self._ctrl.vocabulary.set_enabled(eid, v))
            chk_wrap = QWidget()
            cl = QHBoxLayout(chk_wrap)
            cl.setContentsMargins(10, 0, 10, 0)
            cl.addWidget(chk)
            self._table.setCellWidget(r, 0, chk_wrap)

            self._table.setItem(r, 1, QTableWidgetItem(e.spoken))
            self._table.setItem(r, 2, QTableWidgetItem(e.replacement))
            self._table.setItem(r, 3, QTableWidgetItem(e.category))
            self._table.setItem(r, 4, QTableWidgetItem(e.notes))

            acts = QWidget()
            al = QHBoxLayout(acts)
            al.setContentsMargins(4, 2, 4, 2)
            al.setSpacing(6)
            edit_b = QPushButton("Edit")
            edit_b.setFixedHeight(26)
            edit_b.clicked.connect(lambda _=False, item=e: self._edit_entry(item))
            del_b = QPushButton("Delete")
            del_b.setObjectName("DangerButton")
            del_b.setFixedHeight(26)
            del_b.clicked.connect(lambda _=False, eid=e.id, sp=e.spoken: self._delete_entry(eid, sp))
            al.addWidget(edit_b)
            al.addWidget(del_b)
            self._table.setCellWidget(r, 5, acts)

        self._count_lbl.setText(f"{len(self._entries)} dictionary entries. Enabled entries also bias Whisper recognition hints.")

    def _add_entry(self) -> None:
        dlg = _VocabDialog(None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._ctrl.vocabulary.upsert(
                spoken=dlg.spoken.text(),
                replacement=dlg.replacement.text(),
                category=dlg.category.currentText(),
                case_sensitive=dlg.case_sensitive.isChecked(),
                enabled=dlg.enabled.isChecked(),
                notes=dlg.notes.text(),
            )
            self.refresh()

    def _edit_entry(self, entry: VocabularyEntry) -> None:
        dlg = _VocabDialog(entry, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._ctrl.vocabulary.update(
                entry_id=entry.id,
                spoken=dlg.spoken.text(),
                replacement=dlg.replacement.text(),
                category=dlg.category.currentText(),
                case_sensitive=dlg.case_sensitive.isChecked(),
                enabled=dlg.enabled.isChecked(),
                notes=dlg.notes.text(),
            )
            self.refresh()

    def _delete_entry(self, entry_id: int, spoken: str) -> None:
        reply = QMessageBox.question(self, "Delete Entry", f"Delete rule for '{spoken}'?")
        if reply == QMessageBox.StandardButton.Yes:
            self._ctrl.vocabulary.delete(entry_id)
            self.refresh()

    def _export(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "Export Custom Dictionary", "voxflow-dictionary.json", "JSON (*.json);;CSV (*.csv)"
        )
        if not path_str:
            return
        try:
            count = self._ctrl.vocabulary.export_to_file(Path(path_str))
            QMessageBox.information(self, "Export Complete", f"Exported {count} entries to:\n{path_str}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))

    def _import(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Import Custom Dictionary", "", "Dictionary Files (*.json *.csv)"
        )
        if not path_str:
            return
        try:
            count = self._ctrl.vocabulary.import_from_file(Path(path_str))
            self.refresh()
            QMessageBox.information(self, "Import Complete", f"Imported {count} dictionary entries.")
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))

