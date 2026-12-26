# -*- mode: python ; coding: utf-8 -*-
"""Lean PyInstaller spec for VoxFlow - AI Voice Typing (excludes models & heavy bloat)."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None
project_root = Path(SPECPATH)

icon_path = project_root / "assets" / "icons" / "voxflow.ico"

# Deliberately exclude unused heavy libraries to keep installer compact
excludes = [
    "torch",
    "torchaudio",
    "torchvision",
    "tensorflow",
    "scipy",
    "matplotlib",
    "pandas",
    "PIL",
    "IPython",
    "jupyter",
    "tkinter",
    "pytest",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtNetwork",
    "PySide6.QtPdf",
    "PySide6.QtCharts",
]

datas = []
if icon_path.exists():
    datas.append((str(icon_path), "assets/icons"))

# Bundle faster_whisper package assets (includes silero_vad_v6.onnx required when vad_filter=True)
datas += collect_data_files("faster_whisper")

hiddenimports = [
    "ctranslate2",
    "faster_whisper",
    "tokenizers",
    "onnxruntime",
    "sounddevice",
    "_sounddevice_data",
    "huggingface_hub",
]

a = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoxFlow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(icon_path) if icon_path.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="VoxFlow",
)

