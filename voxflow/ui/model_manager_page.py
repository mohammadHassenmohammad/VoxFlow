"""Model Manager page: download, progress, select, delete, and storage directory control."""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from voxflow.core.hardware_detection import detect_hardware, get_disk_free_mb
from voxflow.core.paths import format_bytes, save_bootstrap_models_dir
from voxflow.ui.theme import PALETTE
from voxflow.ui.widgets import make_card, make_page_header, make_scroll_page


class ModelManagerPage(QWidget):
    """Manages local Faster-Whisper models with real download progress and zero duplicate copies."""

    model_changed = Signal()
    _progress_sig = Signal(str, int, int, str)
    _finished_sig = Signal(str, bool, str)

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctrl = controller
        self._progress_bars: dict[str, QProgressBar] = {}
        self._action_widgets: dict[str, tuple[QPushButton, QPushButton, QPushButton, QLabel]] = {}
        self._progress_sig.connect(self._on_progress)
        self._finished_sig.connect(self._on_finished)
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll, lay = make_scroll_page()
        outer.addWidget(scroll)

        lay.addWidget(
            make_page_header(
                "Speech Model Manager",
                "Models are downloaded separately and stored offline. Install only the model you need.",
            )
        )

        # Storage & Hardware card
        info_card, info_lay = make_card()
        hw = detect_hardware(force_refresh=False)
        gpu_txt = f"{hw.gpu_name} ({hw.gpu_vram_mb} MB VRAM, {'CUDA ready' if hw.cuda_available else 'CPU fallback'})" if hw.gpu_name else "No NVIDIA GPU detected (CPU int8 mode)"
        self._hw_lbl = QLabel(
            f"Hardware: {hw.cpu_cores_physical}C/{hw.cpu_cores_logical}T CPU  •  {hw.ram_total_mb // 1024} GB RAM  •  {gpu_txt}"
        )
        self._hw_lbl.setWordWrap(True)
        self._hw_lbl.setStyleSheet(f"color: {PALETTE['accent']}; font-weight: 500; font-size: 12px;")
        info_lay.addWidget(self._hw_lbl)

        dir_row = QHBoxLayout()
        self._dir_lbl = QLabel("")
        self._dir_lbl.setObjectName("MutedText")
        self._dir_lbl.setWordWrap(True)
        open_btn = QPushButton("Open Folder")
        open_btn.clicked.connect(self._open_folder)
        change_btn = QPushButton("Change Location")
        change_btn.clicked.connect(self._change_location)
        dir_row.addWidget(self._dir_lbl, 1)
        dir_row.addWidget(open_btn)
        dir_row.addWidget(change_btn)
        info_lay.addLayout(dir_row)
        lay.addWidget(info_card)

        # Model cards container
        self._cards_lay = QVBoxLayout()
        self._cards_lay.setSpacing(12)
        lay.addLayout(self._cards_lay)
        lay.addStretch(1)

    def refresh(self) -> None:
        # Clear existing model cards
        while self._cards_lay.count():
            item = self._cards_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._progress_bars.clear()
        self._action_widgets.clear()

        storage_dir = self._ctrl.models.storage_dir
        total_b = self._ctrl.models.get_total_storage_bytes()
        free_mb = get_disk_free_mb(str(storage_dir))
        self._dir_lbl.setText(
            f"Storage: {storage_dir}\nInstalled total: {format_bytes(total_b)}  •  Free space: {free_mb:,} MB"
        )

        selected_key = str(self._ctrl.settings.get("selected_model", "base"))
        active_dl = self._ctrl.models.active_download

        for status in self._ctrl.models.list_statuses(include_advanced=True):
            spec = status.spec
            is_sel = spec.key == selected_key
            card, c_lay = make_card(highlight=is_sel, padding=15)

            top = QHBoxLayout()
            left = QVBoxLayout()
            left.setSpacing(3)
            title_txt = spec.display_name
            if spec.advanced:
                title_txt += "  [Advanced]"
            title = QLabel(title_txt)
            title.setStyleSheet("font-size: 15px; font-weight: 700;")
            meta = QLabel(
                f"Download ~{spec.size_mb} MB  •  Speed: {spec.relative_speed}  •  "
                f"Accuracy: {spec.accuracy_label}  •  {'Multilingual' if spec.multilingual else 'English only'}"
            )
            meta.setStyleSheet(f"color: {PALETTE['text_secondary']}; font-size: 12px;")
            desc = QLabel(f"{spec.description}  {status.compatibility_note}.")
            desc.setObjectName("MutedText")
            desc.setWordWrap(True)
            left.addWidget(title)
            left.addWidget(meta)
            left.addWidget(desc)
            top.addLayout(left, 1)

            right = QVBoxLayout()
            right.setSpacing(6)
            status_lbl = QLabel("")
            status_lbl.setStyleSheet("font-size: 11px; font-weight: 600;")
            if status.installed:
                tag = "ACTIVE • " if is_sel else ""
                status_lbl.setText(f"{tag}INSTALLED ({format_bytes(status.size_bytes)})")
                status_lbl.setStyleSheet(
                    f"color: {PALETTE['accent'] if is_sel else PALETTE['success']}; font-size: 11px; font-weight: 700;"
                )
            else:
                status_lbl.setText("NOT INSTALLED")
                status_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11px; font-weight: 700;")
            right.addWidget(status_lbl)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(6)
            use_btn = QPushButton("Selected" if is_sel else "Use Model")
            use_btn.setObjectName("PrimaryButton" if (status.installed and not is_sel) else "")
            use_btn.setEnabled(status.installed and not is_sel)
            use_btn.clicked.connect(lambda _=False, k=spec.key: self._select_model(k))

            dl_btn = QPushButton("Cancel" if active_dl == spec.key else ("Re-verify" if status.installed else f"Download ({spec.size_mb} MB)"))
            if active_dl == spec.key:
                dl_btn.setObjectName("DangerButton")
                dl_btn.clicked.connect(self._cancel_download)
            else:
                if not status.installed:
                    dl_btn.setObjectName("PrimaryButton")
                dl_btn.setEnabled(active_dl is None)
                dl_btn.clicked.connect(lambda _=False, k=spec.key: self._start_download(k))

            del_btn = QPushButton("Delete")
            del_btn.setObjectName("DangerButton")
            del_btn.setVisible(status.installed)
            del_btn.setEnabled(active_dl != spec.key)
            del_btn.clicked.connect(lambda _=False, k=spec.key, n=spec.display_name: self._delete_model(k, n))

            btn_row.addWidget(use_btn)
            btn_row.addWidget(dl_btn)
            btn_row.addWidget(del_btn)
            right.addLayout(btn_row)
            top.addLayout(right, 0)
            c_lay.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setVisible(active_dl == spec.key)
            c_lay.addWidget(bar)

            self._progress_bars[spec.key] = bar
            self._action_widgets[spec.key] = (use_btn, dl_btn, del_btn, status_lbl)
            self._cards_lay.addWidget(card)

    def _start_download(self, model_key: str) -> None:
        if model_key in self._progress_bars:
            self._progress_bars[model_key].setVisible(True)
            self._progress_bars[model_key].setValue(0)
            self._progress_bars[model_key].setFormat("Preparing download…")
        if model_key in self._action_widgets:
            _, dl_btn, _, _ = self._action_widgets[model_key]
            dl_btn.setText("Cancel")
            dl_btn.setObjectName("DangerButton")
            dl_btn.style().unpolish(dl_btn)
            dl_btn.style().polish(dl_btn)
            try:
                dl_btn.clicked.disconnect()
            except Exception:
                pass
            dl_btn.clicked.connect(self._cancel_download)

        def _worker() -> None:
            try:
                def _prog(done: int, total: int, fname: str) -> None:
                    self._progress_sig.emit(model_key, int(done), int(total), fname)

                self._ctrl.models.download_model(model_key, progress_cb=_prog)
                self._finished_sig.emit(model_key, True, "Download completed and verified.")
            except Exception as exc:
                self._finished_sig.emit(model_key, False, str(exc))

        threading.Thread(target=_worker, name=f"VoxFlowDownload-{model_key}", daemon=True).start()

    def _cancel_download(self) -> None:
        self._ctrl.models.cancel_download()

    def _on_progress(self, model_key: str, done: int, total: int, fname: str) -> None:
        bar = self._progress_bars.get(model_key)
        if bar is None:
            return
        bar.setVisible(True)
        if total > 0:
            pct = max(0, min(100, int((done / total) * 100)))
            bar.setValue(pct)
            bar.setFormat(f"{pct}%  •  {format_bytes(done)} / {format_bytes(total)}  ({fname})")
        else:
            bar.setRange(0, 0)
            bar.setFormat(f"{format_bytes(done)} ({fname})")

    def _on_finished(self, model_key: str, ok: bool, msg: str) -> None:
        if ok:
            # Automatically select if the currently selected model isn't installed
            cur = str(self._ctrl.settings.get("selected_model", "base"))
            if not self._ctrl.models.is_installed(cur):
                self._ctrl.settings.set("selected_model", model_key)
            self.model_changed.emit()
            QMessageBox.information(self, "Model Ready", f"{model_key} is installed and ready for offline transcription.")
        else:
            QMessageBox.warning(self, "Download Interrupted", msg)
        self.refresh()

    def _select_model(self, model_key: str) -> None:
        self._ctrl.whisper.unload()
        self._ctrl.settings.set("selected_model", model_key)
        self.model_changed.emit()
        self.refresh()

    def _delete_model(self, model_key: str, display_name: str) -> None:
        reply = QMessageBox.question(
            self,
            "Delete Speech Model",
            f"Delete '{display_name}' from disk to free storage space?\nYou can re-download it anytime.",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if self._ctrl.whisper.loaded_info.get("model_key") == model_key:
            self._ctrl.whisper.unload()
        try:
            freed = self._ctrl.models.delete_model(model_key)
            self.model_changed.emit()
            self.refresh()
            QMessageBox.information(self, "Model Deleted", f"Freed {format_bytes(freed)} of disk space.")
        except Exception as exc:
            QMessageBox.critical(self, "Delete Failed", str(exc))

    def _open_folder(self) -> None:
        folder = self._ctrl.models.storage_dir
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]

    def _change_location(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Choose Model Storage Directory",
            str(self._ctrl.models.storage_dir),
        )
        if not chosen:
            return
        self._ctrl.whisper.unload()
        self._ctrl.models.set_storage_dir(chosen)
        self._ctrl.settings.set("model_storage_dir", chosen)
        save_bootstrap_models_dir(chosen)
        self.model_changed.emit()
        self.refresh()

