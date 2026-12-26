"""Typed domain exceptions for clear error reporting and recovery actions."""

from __future__ import annotations


class VoxFlowError(Exception):
    """Base error for VoxFlow with optional user-facing recovery hint."""

    def __init__(self, message: str, hint: str = "", code: str = "ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.code = code


class MicrophoneError(VoxFlowError):
    """Raised when a microphone is missing, disconnected, or permission denied."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Check that your microphone is connected and enabled in Windows Privacy Settings → Microphone.",
            code="MIC_ERROR",
        )


class ModelMissingError(VoxFlowError):
    """Raised when the selected speech model is not downloaded locally."""

    def __init__(self, model_key: str, message: str = "") -> None:
        super().__init__(
            message or f"Speech model '{model_key}' is not installed locally.",
            "Open Model Manager to download the selected model.",
            code="MODEL_MISSING",
        )
        self.model_key = model_key


class ModelDownloadError(VoxFlowError):
    """Raised when downloading or validating a speech model fails."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Check your internet connection and available disk space, then retry the download.",
            code="DOWNLOAD_ERROR",
        )


class InsufficientMemoryError(VoxFlowError):
    """Raised when available RAM/VRAM is too low to load the selected model."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Close unused applications or switch to a smaller model (Tiny or Base) in Model Manager.",
            code="LOW_MEMORY",
        )


class CudaInitError(VoxFlowError):
    """Raised when NVIDIA CUDA initialization fails."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Falling back to CPU inference. Verify NVIDIA drivers and CUDA runtime libraries if you want GPU mode.",
            code="CUDA_ERROR",
        )


class TranscriptionError(VoxFlowError):
    """Raised when Faster-Whisper transcription fails."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Try recording again, or switch to Balanced/Battery Saver mode in Performance Settings.",
            code="TRANSCRIPTION_ERROR",
        )


class ShortcutConflictError(VoxFlowError):
    """Raised when a requested global shortcut conflicts with OS or another action."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Choose a different key combination such as Ctrl+Alt+Space or Ctrl+Shift+Space.",
            code="SHORTCUT_CONFLICT",
        )


class ClipboardError(VoxFlowError):
    """Raised when reading or writing the Windows clipboard fails."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Another app may temporarily hold the clipboard. Your transcription is preserved in History.",
            code="CLIPBOARD_ERROR",
        )


class InsertionError(VoxFlowError):
    """Raised when automatic text insertion into the target app fails."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Your transcription has been preserved. Click Copy to paste it manually.",
            code="INSERTION_ERROR",
        )


class DatabaseError(VoxFlowError):
    """Raised when local SQLite storage operations fail."""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(
            message,
            hint or "Check that VoxFlow has write permission to its LocalAppData folder.",
            code="DATABASE_ERROR",
        )

