"""AI Correction page: RAW / SMART / PROFESSIONAL modes, context, optional local LLM, and live tester."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.constants import CONTEXT_MODES, CORRECTION_MODES
from voxflow.correction.text_processor import CorrectionOptions, TextProcessor
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import make_card, make_page_header, make_row, make_scroll_page


class CorrectionPage(QWidget):
    """Configures deterministic intelligent correction and optional local LLM."""

    setting_changed = Signal(str, object)

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._processor = TextProcessor()
        self._build_ui()
        self.load_from_settings()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "AI Correction Engine",
                "Transform raw speech into clean, readable writing locally—no mandatory cloud API or large LLM required.",
            )
        )

        # Modes card
        mode_card, mode_lay = make_card()
        t1 = QLabel("Correction & Writing Context")
        t1.setObjectName("SectionTitle")
        mode_lay.addWidget(t1)

        self._mode_combo = QComboBox()
        for key, label, desc in CORRECTION_MODES:
            self._mode_combo.addItem(f"{label} — {desc}", key)
        self._mode_combo.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("correction_mode", self._mode_combo.currentData())
        )
        mode_lay.addWidget(make_row("Default Correction Mode", self._mode_combo))

        self._ctx_combo = QComboBox()
        for key, label, desc in CONTEXT_MODES:
            self._ctx_combo.addItem(f"{label} — {desc}", key)
        self._ctx_combo.currentIndexChanged.connect(
            lambda: self.setting_changed.emit("context_mode", self._ctx_combo.currentData())
        )
        mode_lay.addWidget(make_row("Default Context Mode", self._ctx_combo))

        self._chk_fillers = QCheckBox("Remove hesitation fillers (um, uh, erm, you know, etc.)")
        self._chk_fillers.toggled.connect(lambda v: self.setting_changed.emit("remove_fillers", v))
        mode_lay.addWidget(self._chk_fillers)

        self._chk_repeats = QCheckBox("Remove accidental repeated words (e.g. 'the the', 'I I')")
        self._chk_repeats.toggled.connect(lambda v: self.setting_changed.emit("remove_repeats", v))
        mode_lay.addWidget(self._chk_repeats)

        self._chk_spoken_punct = QCheckBox("Convert spoken punctuation ('comma', 'period', 'new line', 'question mark')")
        self._chk_spoken_punct.toggled.connect(lambda v: self.setting_changed.emit("spoken_punctuation", v))
        mode_lay.addWidget(self._chk_spoken_punct)

        self._chk_cap = QCheckBox("Smart capitalization and sentence punctuation")
        self._chk_cap.toggled.connect(lambda v: self.setting_changed.emit("smart_capitalization", v))
        mode_lay.addWidget(self._chk_cap)

        self._chk_expr = QCheckBox("Expression-aware ending punctuation (detects questions vs statements)")
        self._chk_expr.toggled.connect(lambda v: self.setting_changed.emit("expression_aware_formatting", v))
        mode_lay.addWidget(self._chk_expr)

        self._chk_vocab = QCheckBox("Apply Custom Dictionary replacements")
        self._chk_vocab.toggled.connect(lambda v: self.setting_changed.emit("apply_vocabulary", v))
        mode_lay.addWidget(self._chk_vocab)
        lay.addWidget(mode_card)

        # Optional local LLM card
        llm_card, llm_lay = make_card()
        t2 = QLabel("Optional Local LLM Refinement (Advanced)")
        t2.setObjectName("SectionTitle")
        llm_lay.addWidget(t2)
        note = QLabel(
            "Disabled by default. Connects strictly to loopback (127.0.0.1 / localhost) such as Ollama. "
            "Dictated text is NEVER sent to external cloud providers."
        )
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        llm_lay.addWidget(note)

        self._llm_enabled = QCheckBox("Enable optional local LLM post-editing")
        self._llm_enabled.toggled.connect(lambda v: self.setting_changed.emit("local_llm_enabled", v))
        llm_lay.addWidget(self._llm_enabled)

        self._llm_endpoint = QLineEdit()
        self._llm_endpoint.setPlaceholderText("http://127.0.0.1:11434/api/generate")
        self._llm_endpoint.editingFinished.connect(
            lambda: self.setting_changed.emit("local_llm_endpoint", self._llm_endpoint.text().strip())
        )
        llm_lay.addWidget(make_row("Local Endpoint", self._llm_endpoint, "Only localhost / 127.0.0.1 addresses are permitted."))

        self._llm_model = QLineEdit()
        self._llm_model.setPlaceholderText("llama3.2:1b")
        self._llm_model.editingFinished.connect(
            lambda: self.setting_changed.emit("local_llm_model", self._llm_model.text().strip())
        )
        llm_lay.addWidget(make_row("Local Model Name", self._llm_model))

        self._llm_timeout = QSpinBox()
        self._llm_timeout.setRange(3, 60)
        self._llm_timeout.setSuffix(" s")
        self._llm_timeout.valueChanged.connect(lambda v: self.setting_changed.emit("local_llm_timeout_s", v))
        llm_lay.addWidget(make_row("Request Timeout", self._llm_timeout))
        lay.addWidget(llm_card)

        # Interactive correction tester
        test_card, test_lay = make_card()
        t3 = QLabel("Test Correction Pipeline")
        t3.setObjectName("SectionTitle")
        test_lay.addWidget(t3)

        self._test_in = QPlainTextEdit()
        self._test_in.setPlaceholderText(
            "Example: hey um i want to update the react js component and fix the the error comma can you check https://example.com"
        )
        self._test_in.setFixedHeight(78)
        test_lay.addWidget(self._test_in)

        run_row = QHBoxLayout()
        run_btn = QPushButton("Run Correction Preview")
        run_btn.setObjectName("PrimaryButton")
        run_btn.clicked.connect(self._run_preview)
        self._steps_lbl = QLabel("")
        self._steps_lbl.setStyleSheet(f"color: {PALETTE['accent']}; font-size: 12px;")
        run_row.addWidget(run_btn)
        run_row.addSpacing(10)
        run_row.addWidget(self._steps_lbl, 1)
        test_lay.addLayout(run_row)

        self._test_out = QPlainTextEdit()
        self._test_out.setReadOnly(True)
        self._test_out.setFixedHeight(78)
        self._test_out.setPlaceholderText("Corrected output will appear here…")
        test_lay.addWidget(self._test_out)
        lay.addWidget(test_card)

        lay.addStretch(1)

    def _run_preview(self) -> None:
        raw = self._test_in.toPlainText().strip()
        if not raw:
            return
        s = self._ctrl.settings
        opts = CorrectionOptions(
            mode=str(s.get("correction_mode", "smart")),
            context_mode=str(s.get("context_mode", "general")),
            remove_fillers=bool(s.get("remove_fillers", True)),
            remove_repeats=bool(s.get("remove_repeats", True)),
            spoken_punctuation=bool(s.get("spoken_punctuation", True)),
            smart_capitalization=bool(s.get("smart_capitalization", True)),
            apply_vocabulary=bool(s.get("apply_vocabulary", True)),
            expression_aware_formatting=bool(s.get("expression_aware_formatting", True)),
            local_llm_enabled=bool(s.get("local_llm_enabled", False)),
            local_llm_endpoint=str(s.get("local_llm_endpoint", "http://127.0.0.1:11434/api/generate")),
            local_llm_model=str(s.get("local_llm_model", "llama3.2:1b")),
            local_llm_timeout_s=int(s.get("local_llm_timeout_s", 12)),
        )
        vocab = self._ctrl.vocabulary.list_all(enabled_only=True)
        res = self._processor.process(raw, opts, vocab)
        self._test_out.setPlainText(res.corrected_text)
        info = f"Steps: {', '.join(res.applied_steps)}" if res.applied_steps else "No changes needed."
        if res.note:
            info += f"  •  {res.note}"
        self._steps_lbl.setText(info)

    def load_from_settings(self) -> None:
        s = self._ctrl.settings
        self._mode_combo.blockSignals(True)
        i = self._mode_combo.findData(s.get("correction_mode", "smart"))
        if i >= 0:
            self._mode_combo.setCurrentIndex(i)
        self._mode_combo.blockSignals(False)

        self._ctx_combo.blockSignals(True)
        i = self._ctx_combo.findData(s.get("context_mode", "general"))
        if i >= 0:
            self._ctx_combo.setCurrentIndex(i)
        self._ctx_combo.blockSignals(False)

        for chk, key in (
            (self._chk_fillers, "remove_fillers"),
            (self._chk_repeats, "remove_repeats"),
            (self._chk_spoken_punct, "spoken_punctuation"),
            (self._chk_cap, "smart_capitalization"),
            (self._chk_expr, "expression_aware_formatting"),
            (self._chk_vocab, "apply_vocabulary"),
            (self._llm_enabled, "local_llm_enabled"),
        ):
            chk.blockSignals(True)
            chk.setChecked(bool(s.get(key, False)))
            chk.blockSignals(False)

        self._llm_endpoint.setText(str(s.get("local_llm_endpoint", "http://127.0.0.1:11434/api/generate")))
        self._llm_model.setText(str(s.get("local_llm_model", "llama3.2:1b")))
        self._llm_timeout.blockSignals(True)
        self._llm_timeout.setValue(int(s.get("local_llm_timeout_s", 12)))
        self._llm_timeout.blockSignals(False)

