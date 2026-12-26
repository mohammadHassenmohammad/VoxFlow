<div align="center">

<img src="docs/screenshots/logo.png" alt="VoxFlow Logo" width="84" height="84" />

# VoxFlow

**Free, offline, privacy-first AI voice typing for Windows.**  
Speak naturally in any app—press a hotkey, release, and watch your words appear right at your cursor.

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-181A1F?style=flat-square&logo=windows&logoColor=white)
![Python 3.11–3.13](https://img.shields.io/badge/Python-3.11%E2%80%933.13-181A1F?style=flat-square&logo=python&logoColor=white)
![Faster-Whisper](https://img.shields.io/badge/Engine-Faster--Whisper%20(CTranslate2)-181A1F?style=flat-square)
![Offline](https://img.shields.io/badge/Privacy-100%25%20Offline-14261E?style=flat-square&color=4CC38A)
![Idle RAM](https://img.shields.io/badge/Idle%20RAM-3.5%20MB-1D2436?style=flat-square&color=6E8FF5)
![Installer](https://img.shields.io/badge/Installer-89%20MB-181A1F?style=flat-square)

[Quick Install](#-installation) · [How It Works](#-how-it-works) · [Screenshots](#-screenshots) · [Specifications](SPECIFICATIONS.md) · [Troubleshooting](TROUBLESHOOTING.md)

</div>

---

## Why VoxFlow?

Most voice-typing tools require subscriptions, send your microphone audio to cloud servers, or idle at 300–600 MB of RAM inside Electron. **VoxFlow** takes a different approach:

- **Ultra-lightweight Wake-on-Key**: A pure Win32 daemon (`~3.5 MB` RAM, `0%` idle CPU) sleeps in your system tray until you press your shortcut—even when the dashboard window is completely closed. When dictation finishes, the worker **exits immediately**, returning 100% of audio and Whisper RAM to Windows.
- **100% Offline & Private**: Powered locally by **Faster-Whisper (CTranslate2)**. Zero accounts, zero API keys, zero telemetry, zero audio uploads.
- **Works Everywhere on Windows**: Chrome, Edge, VS Code, Antigravity IDE, Microsoft Word, Notepad, WhatsApp Desktop, Discord, and any standard text control.
- **Accurate & Verbatim by Default**: `RAW` mode with `beam_size=3` and anti-hallucination guards types **exactly what you say**—or switch to **Smart** or **Professional** mode anytime.
- **Instant Native Pill Overlay**: Anti-aliased frosted capsule built with Windows GDI+ (`5.5 ms` show, zero Qt import during dictation).
- **Small Footprint**: **`89.0 MB`** compressed Windows installer (speech models downloaded separately—only install the model you want).

---

## Measured Performance

Measured on **Intel Core i5-12500H (12C/16T) · 16 GB RAM · Windows 11 · Base model (CPU `int8`, `beam=3`)**:

| Metric | Measured Value |
|---|---|
| **Idle background RAM (`--daemon`)** | **`3.4 – 3.5 MB` Working Set** (`27.3 MB` Private) |
| **Native pill appear latency** | **`5.5 ms`** (zero Qt) |
| **Transcription speed (`2.8–8.6s` speech)** | **`0.74 – 0.98 s`** |
| **Transcription speed (`17.4s` speech)** | **`0.97 s`** (~18× real-time) |
| **Transcription speed (`30.3s` speech)** | **`1.12 s`** (~27× real-time) |
| **Windows Installer size** | **`89.0 MB`** (`lzma2/max`) |
| **Base speech model (separate download)** | **`141.0 MB`** |
| **Automated test suite** | **`29 / 29 passing`** |

See [SPECIFICATIONS.md](SPECIFICATIONS.md) for full benchmarks, strategies, model tables, and architecture details.

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="VoxFlow Dashboard" width="92%" />
</p>

<p align="center">
  <img src="docs/screenshots/overlay.png" alt="VoxFlow Floating Dictation Pill" width="320" />
  <br />
  <sub>Compact, non-focus-stealing floating dictation pill centered above the taskbar</sub>
</p>

| Voice & Insertion | Keyboard Shortcuts |
| :---: | :---: |
| <img src="docs/screenshots/voice.png" alt="Voice Settings" width="100%" /> | <img src="docs/screenshots/shortcuts.png" alt="Keyboard Shortcuts" width="100%" /> |
| **AI Correction Engine** | **Speech Model Manager** |
| <img src="docs/screenshots/correction.png" alt="Correction Engine" width="100%" /> | <img src="docs/screenshots/models.png" alt="Model Manager" width="100%" /> |

<p align="center">
  <img src="docs/screenshots/performance.png" alt="Performance and Privacy" width="88%" />
</p>

---

## How It Works

```mermaid
flowchart LR
    A["Press Hotkey\nCtrl+Alt+Space"] --> B["Wake Daemon (--daemon)\nPure Win32 • ~3.5 MB RAM"]
    B -->|"Instant pill (5.5 ms)"| C["Floating Frosted Pill"]
    B -->|"Spawns worker\nwith target HWND"| D["Dictation Worker (--dictate)\nOpens mic FIRST • Zero Qt"]
    D -->|"Preloads Whisper\nwhile you speak"| E["Faster-Whisper (CTranslate2)\n100% Offline • beam=3"]
    E --> F["Text Processor\nRAW / Smart / Professional"]
    F --> G["Win32 Inserter\nClipboard preserve + restore"]
    G -->|"Exits immediately\n100% RAM freed"| B
```

1. **Press & hold `Ctrl + Alt + Space`** in any Windows app.
2. Wait for the frosted pill's **coral dot + short beep**, then speak naturally.
3. **Release** (or press `Escape` to cancel).
4. VoxFlow transcribes offline, safely preserves your clipboard, inserts text at your original cursor position, flashes `Done · N words`, and exits right back to **`3.5 MB`** idle.

---

## Keyboard Shortcuts

| Action | Default Shortcut |
|---|---|
| Push-to-Talk (Hold to record, release to insert) | `Ctrl + Alt + Space` |
| Toggle-to-Talk (Press once to start / again to stop) | `Ctrl + Shift + Space` |
| Cancel Recording (active only while recording) | `Escape` |
| Reprocess Previous Transcription | `Ctrl + Alt + R` |
| Open VoxFlow Window | `Ctrl + Alt + O` |
| Open Settings | `Ctrl + Alt + ,` |

All shortcuts are customizable with OS conflict detection and live hook testing in **Shortcuts**.

---

## Installation

### Option 1: Windows Installer (Recommended)
1. Download `VoxFlow-Setup-1.0.0.exe` (**89 MB**) from Releases (or build locally using `.\build_windows.ps1`).
2. Run the installer (per-user install, no administrator rights required; Desktop icon and Windows startup are optional and **off by default**).
3. Open **VoxFlow → Models** and download **Base (~141 MB)** (or **Tiny ~75 MB** for ultra-low-power laptops).
4. Close the window when finished—VoxFlow stays ready in your system tray at **`~3.5 MB`** RAM.

### Option 2: Run from Source
```powershell
git clone https://github.com/mohammadHassenmohammad/VoxFlow.git
cd VoxFlow

# Create virtual environment (Python 3.11–3.13)
python -m venv .venv

# Install minimal runtime dependencies
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Launch VoxFlow
.\.venv\Scripts\python.exe main.py
```

### Option 3: Build Executable & Installer
Requires **Inno Setup 6**:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build_windows.ps1
```

---

## Core Features

- **Global Hotkeys (`WH_KEYBOARD_LL` + `GetAsyncKeyState` modifier check)** — Hold-to-Talk and Toggle-to-Talk, conflict detection, never gets stuck mid-hold.
- **Offline Speech Recognition** — Faster-Whisper `tiny`, `base`, `small`, `medium`, `large-v3-turbo`, `distil-small.en` with CPU `int8` and automatic CUDA `int8_float16` detection/fallback.
- **Correction Modes** — `RAW` (verbatim default), `SMART` (fillers, repeats, grammar, spoken punctuation, entity protection), `PROFESSIONAL`, plus optional **localhost-only** LLM refinement (blocks external cloud endpoints).
- **Custom Dictionary** — Personalized spoken-to-written rules (`react js` → `React.js`), JSON/CSV import & export.
- **Safe Text Insertion** — Target `HWND` verification, multi-format clipboard preservation/restore, modifier release before `Ctrl+V`, direct Unicode `SendInput` fallback.
- **Local SQLite History** — Search, edit, copy, reprocess, export (TXT/CSV/JSON), auto-prune, or disable completely.
- **Power Profiles** — `Battery Saver`, `Balanced`, and `Performance` with real CPU/RAM/GPU/battery metrics.

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Repository Structure

```text
main.py                    3-mode dispatcher (--daemon / --dictate / --ui)
voxflow/
  app/                     Wake daemon, dictation worker, Qt window, tray, controller
  audio/                   On-demand SoundDevice recorder, device manager, Silero ONNX VAD
  speech/                  Faster-Whisper engine, resumable model manager, prompt hints
  correction/              RAW / Smart / Professional pipeline, entity guard, local LLM
  shortcuts/               Win32 WH_KEYBOARD_LL hook, conflict detector, shortcut manager
  insertion/               Target HWND guard, clipboard snapshot/restore, SendInput
  database/                WAL-mode SQLite settings, history, and vocabulary stores
  ui/                      GDI+ native pill, graphite theme, 9 PySide6 pages
  core/                    Constants, paths, Win32 IPC, hardware detection, power profiles
docs/screenshots/          Real application screenshots & logo
installer/                 Inno Setup 6 script (VoxFlow-Setup-1.0.0.exe)
tests/                     29 unit & integration tests
SPECIFICATIONS.md          Complete technical specification & measured benchmarks
TROUBLESHOOTING.md         Practical fixes for mic, CUDA, hotkeys, and insertion
```

---

## Privacy

- Speech is transcribed **100% locally**—nothing is uploaded.
- Microphone is activated **only** during explicit dictation.
- Raw audio buffers are released immediately after transcription.
- Dictated text is redacted from logs by default.
- No telemetry, no analytics, no accounts, no API keys required.

---

## Documentation

- [Complete Technical Specifications](SPECIFICATIONS.md)
- [Troubleshooting Guide](TROUBLESHOOTING.md)
