"""Offline speech model manager: download with progress, inspect, select, and delete."""

from __future__ import annotations

import logging
import shutil
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

from voxflow.core.constants import MODEL_CATALOG, ModelSpec
from voxflow.core.errors import ModelDownloadError
from voxflow.core.hardware_detection import detect_hardware, get_disk_free_mb
from voxflow.core.paths import format_bytes, get_directory_size_bytes, resolve_models_dir

logger = logging.getLogger("voxflow.models")

REQUIRED_MODEL_FILES = ("model.bin", "config.json")


@dataclass
class InstalledModelStatus:
    """Real on-disk status for a model in MODEL_CATALOG."""

    spec: ModelSpec
    installed: bool
    path: Path
    size_bytes: int
    compatibility_note: str
    is_compatible: bool


class ModelManager:
    """Manages Faster-Whisper model directories cleanly without duplicate files."""

    def __init__(self, configured_dir: str = "") -> None:
        self._configured_dir = configured_dir
        self._cancel_event = threading.Event()
        self._downloading_key: Optional[str] = None
        self._lock = threading.Lock()

    @property
    def storage_dir(self) -> Path:
        return resolve_models_dir(self._configured_dir)

    def set_storage_dir(self, new_dir: str) -> Path:
        self._configured_dir = new_dir.strip()
        return self.storage_dir

    def get_model_path(self, model_key: str) -> Path:
        safe_key = model_key.replace("/", "_").replace("\\", "_")
        return self.storage_dir / f"whisper-{safe_key}"

    def is_installed(self, model_key: str) -> bool:
        path = self.get_model_path(model_key)
        if not path.is_dir():
            return False
        for fname in REQUIRED_MODEL_FILES:
            fpath = path / fname
            if not fpath.exists() or fpath.stat().st_size == 0:
                return False
        # Verify model.bin isn't tiny/corrupt
        return (path / "model.bin").stat().st_size > 1_000_000

    def get_installed_size_bytes(self, model_key: str) -> int:
        return get_directory_size_bytes(self.get_model_path(model_key))

    def get_total_storage_bytes(self) -> int:
        return get_directory_size_bytes(self.storage_dir)

    def check_compatibility(self, spec: ModelSpec) -> tuple[bool, str]:
        hw = detect_hardware()
        if hw.cuda_available and hw.gpu_vram_mb >= spec.vram_mb:
            return (True, f"Runs fast on {hw.gpu_name or 'GPU'} ({hw.gpu_vram_mb} MB VRAM) & CPU")
        if hw.ram_total_mb >= spec.ram_mb + 1500:
            if hw.cuda_available and hw.gpu_vram_mb > 0 and hw.gpu_vram_mb < spec.vram_mb:
                return (True, f"Fits in RAM ({hw.ram_total_mb // 1024} GB); recommend CPU int8 or int8_float16")
            return (True, f"Compatible with CPU int8 ({hw.ram_total_mb // 1024} GB RAM)")
        return (False, f"Requires ~{spec.ram_mb} MB RAM (tight on this system)")

    def list_statuses(self, include_advanced: bool = True) -> List[InstalledModelStatus]:
        statuses: List[InstalledModelStatus] = []
        for spec in MODEL_CATALOG.values():
            if spec.advanced and not include_advanced:
                continue
            path = self.get_model_path(spec.key)
            installed = self.is_installed(spec.key)
            size_b = get_directory_size_bytes(path) if installed else 0
            compat, note = self.check_compatibility(spec)
            statuses.append(
                InstalledModelStatus(
                    spec=spec,
                    installed=installed,
                    path=path,
                    size_bytes=size_b,
                    compatibility_note=note,
                    is_compatible=compat,
                )
            )
        return statuses

    def cancel_download(self) -> None:
        """Signal an in-progress model download to stop cleanly."""
        self._cancel_event.set()

    @property
    def active_download(self) -> Optional[str]:
        with self._lock:
            return self._downloading_key

    def download_model(
        self,
        model_key: str,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
    ) -> Path:
        """Download a Faster-Whisper CTranslate2 model from Hugging Face with real progress.

        progress_cb receives (bytes_downloaded, total_bytes, current_filename).
        """
        if model_key not in MODEL_CATALOG:
            raise ModelDownloadError(f"Unknown speech model '{model_key}'.")

        spec = MODEL_CATALOG[model_key]
        with self._lock:
            if self._downloading_key is not None:
                raise ModelDownloadError(
                    f"Already downloading '{self._downloading_key}'.",
                    "Wait for the current download to finish or cancel it first.",
                )
            self._downloading_key = model_key
            self._cancel_event.clear()

        dest_dir = self.get_model_path(model_key)
        try:
            # Verify free disk space (model size + 150 MB safety buffer)
            free_mb = get_disk_free_mb(str(self.storage_dir))
            if free_mb and free_mb < spec.size_mb + 150:
                raise ModelDownloadError(
                    f"Not enough disk space to download {spec.display_name}.",
                    f"Need at least {spec.size_mb + 150} MB free; found {free_mb} MB on {self.storage_dir.drive or self.storage_dir}.",
                )

            from huggingface_hub import HfApi

            api = HfApi()
            try:
                repo_info = api.repo_info(repo_id=spec.repo_id, files_metadata=True)
            except Exception as exc:
                raise ModelDownloadError(
                    f"Could not contact Hugging Face for '{spec.display_name}': {exc}",
                    "Verify your internet connection and retry.",
                ) from exc

            # Only fetch essential CTranslate2 inference files (no duplicate safetensors/md/extra blobs)
            allowed_exact = {
                "config.json",
                "model.bin",
                "tokenizer.json",
                "vocabulary.txt",
                "vocabulary.json",
                "preprocessor_config.json",
            }
            files_to_fetch: List[tuple[str, int]] = []
            total_bytes = 0
            for sibling in repo_info.siblings or []:
                fname = sibling.rfilename
                if fname in allowed_exact:
                    fsize = int(getattr(sibling, "size", 0) or 0)
                    files_to_fetch.append((fname, fsize))
                    total_bytes += fsize

            if not any(name == "model.bin" for name, _ in files_to_fetch):
                raise ModelDownloadError(
                    f"Model repository '{spec.repo_id}' is missing model.bin."
                )

            dest_dir.mkdir(parents=True, exist_ok=True)
            downloaded_total = 0

            # Download smaller metadata files first, model.bin last
            files_to_fetch.sort(key=lambda item: item[1])

            for fname, expected_size in files_to_fetch:
                if self._cancel_event.is_set():
                    raise ModelDownloadError("Download cancelled by user.", "You can resume or retry anytime.")

                target_file = dest_dir / fname
                part_file = dest_dir / f"{fname}.part"

                # Skip already completed file
                if target_file.exists() and expected_size > 0 and target_file.stat().st_size == expected_size:
                    downloaded_total += expected_size
                    if progress_cb:
                        progress_cb(downloaded_total, total_bytes, fname)
                    continue

                url = f"https://huggingface.co/{spec.repo_id}/resolve/main/{fname}"
                existing_part = part_file.stat().st_size if part_file.exists() else 0
                headers = {"User-Agent": "VoxFlow/1.0"}
                mode = "wb"
                if existing_part > 0 and (expected_size == 0 or existing_part < expected_size):
                    headers["Range"] = f"bytes={existing_part}-"
                    mode = "ab"
                else:
                    existing_part = 0

                req = urllib.request.Request(url, headers=headers)
                try:
                    with urllib.request.urlopen(req, timeout=60) as resp:
                        # If server ignored Range (HTTP 200), restart cleanly
                        if resp.status == 200 and mode == "ab":
                            mode = "wb"
                            existing_part = 0
                        file_done = existing_part
                        if progress_cb:
                            progress_cb(downloaded_total + file_done, total_bytes, fname)
                        with part_file.open(mode) as out_f:
                            while True:
                                if self._cancel_event.is_set():
                                    raise ModelDownloadError(
                                        "Download cancelled by user.",
                                        "Partial download saved; retrying will resume where it left off.",
                                    )
                                chunk = resp.read(256 * 1024)
                                if not chunk:
                                    break
                                out_f.write(chunk)
                                file_done += len(chunk)
                                if progress_cb:
                                    progress_cb(downloaded_total + file_done, total_bytes, fname)
                    part_file.replace(target_file)
                    downloaded_total += max(file_done, expected_size)
                except ModelDownloadError:
                    raise
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    raise ModelDownloadError(
                        f"Download interrupted while fetching {fname}: {exc}",
                        "Check your internet connection. Retrying will resume the partial file.",
                    ) from exc

            if not self.is_installed(model_key):
                raise ModelDownloadError("Downloaded model failed integrity verification.")

            logger.info(
                "Installed model '%s' at %s (%s).",
                model_key,
                dest_dir,
                format_bytes(self.get_installed_size_bytes(model_key)),
            )
            return dest_dir
        finally:
            with self._lock:
                self._downloading_key = None

    def delete_model(self, model_key: str) -> int:
        """Delete a downloaded model directory and return bytes freed."""
        path = self.get_model_path(model_key)
        if not path.exists():
            return 0
        freed = get_directory_size_bytes(path)
        shutil.rmtree(path, ignore_errors=False)
        logger.info("Deleted model '%s' (%s freed).", model_key, format_bytes(freed))
        return freed

