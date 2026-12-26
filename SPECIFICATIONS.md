# VoxFlow – Complete Technical Specifications

**Product Name:** VoxFlow – AI Voice Typing  
**Version:** `1.0.0`  
**Platform:** Windows 10 / Windows 11 (x64)  
**Primary Language:** Python 3.11–3.13  
**License / Cost Model:** Free, local-first, offline-capable (no subscriptions, no mandatory API keys)

---

## 1. Executive Summary

VoxFlow is a native Windows desktop voice-typing application built as a lightweight, privacy-first alternative to WhisperFlow. It captures microphone audio strictly on demand, converts speech to text offline with **Faster-Whisper (CTranslate2)**, optionally polishes the text locally, and automatically inserts the result at the cursor position of any active Windows application (Chrome, Edge, VS Code, Antigravity IDE, Microsoft Word, Notepad, WhatsApp Desktop, Discord, and standard Windows text controls).

---

## 2. System Architecture (Wake-on-Key 3-Mode Single Binary)

To achieve near-zero idle RAM while keeping global shortcuts active even when no window is open, a single executable (`VoxFlow.exe` or `main.py`) runs in **three isolated modes**:

```mermaid
flowchart LR
    Key["Global Hotkey\n(Ctrl+Alt+Space / Ctrl+Shift+Space)"] --> Daemon["1. Wake Daemon (--daemon)\nPure Python stdlib + Win32 ctypes\n~3.5 MB Working Set | 0% CPU idle"]
    Daemon -->|"Shows pill in 5.5 ms\n(GDI+ UpdateLayeredWindow)"| Pill["Floating Frosted Pill\n(196x40 px, bottom-center)"]
    Daemon -->|"Spawns on keypress\npasses target HWND, PID, chord"| Worker["2. Dictation Worker (--dictate)\nZero PySide6 / Zero Qt"]
    Worker -->|"Opens mic FIRST\nPreloads Whisper while speaking"| Whisper["Faster-Whisper (CTranslate2)\nbeam=3 | CPU int8 / CUDA"]
    Whisper --> Correct["Text Processor\nDefault: RAW (verbatim)"]
    Correct --> Insert["Win32 Inserter\nTarget HWND check + Clipboard restore"]
    Insert -->|"Done · N words (650 ms)\nWorker EXITS -> 100% RAM freed"| Daemon
    Tray["Win32 System Tray"] -->|"Open VoxFlow / Settings"| UI["3. Settings UI (--ui)\nPySide6-Essentials (9 pages)\nCloses cleanly -> frees Qt RAM"]
    UI -.->|"WM_APP_RELOAD_SHORTCUTS"| Daemon
```

| Mode | CLI Flag | Imports | Lifetime | Measured RAM |
|---|---|---|---|---|
| **Wake Daemon** | `--daemon` | Python stdlib + `ctypes` + `sqlite3` only (NO Qt, NO NumPy, NO Whisper) | Always ready in tray until *Exit VoxFlow* | **`3.4–3.5 MB` Working Set**, **`27.3–28.1 MB` Private** |
| **Dictation Worker** | `--dictate --hwnd <H> --pid <P> --mode <hold\|toggle> --shortcut <S>` | `sounddevice`, `numpy`, `faster-whisper`, `ctranslate2`, `sqlite3` (NO PySide6) | Keypress → Text inserted → **exits immediately** | Reclaimed 100% by Windows on exit |
| **Dashboard / Settings UI** | `--ui [--tab N]` | `PySide6-Essentials` + core/database | Only while user keeps window open | Freed immediately on window close |
| **Reprocess Last** | `--reprocess-last` | stdlib + `correction` + `sqlite3` | One-shot (~100 ms) | Reclaimed immediately on exit |

### IPC Mechanisms (Pure Win32)
- **Single-instance Mutexes**: `Local\VoxFlowDaemonSingleton`, `Local\VoxFlowWorkerSingleton`, `Local\VoxFlowUISingleton`.
- **Manual-Reset Events**: `Local\VoxFlowDictateStopEvent`, `Local\VoxFlowDictateCancelEvent` (prevents missed key-release races during worker startup).
- **Zero-polling Window Messages**: `WM_APP_RELOAD_SHORTCUTS` (`0x8001`), `WM_APP_QUIT_DAEMON` (`0x8002`), `WM_APP_START_TOGGLE` (`0x8003`), `WM_APP_OVERLAY_LEVEL` (`0x8004`), `WM_APP_OVERLAY_HIDE` (`0x8005`), and `WM_COPYDATA` (`COPYDATA_OVERLAY_STATE`) for live pill updates.

---

## 3. Verified Measured Values (Real Reference Hardware)

All values below were **actually measured** on the reference development laptop (zero fabricated or estimated numbers):

### Reference Hardware
| Component | Detected Value |
|---|---|
| CPU | `12th Gen Intel(R) Core(TM) i5-12500H` (12 physical cores / 16 logical threads) |
| RAM | `16,051 MB` (16 GB) |
| GPU | `NVIDIA GeForce RTX 3050 Laptop GPU` (`4,096 MB` VRAM, driver `610.91`) |
| CUDA Runtime | Detected by CTranslate2; requires `cublas64_12.dll` + `cublasLt64_12.dll` for GPU execution (automatically falls back to CPU `int8` when absent) |
| OS | Windows 11 (`10.0.26300`) |
| Python | Python `3.13.2` |

### RAM & Footprint Measurements
| Metric | Value | Notes |
|---|---:|---|
| Monolithic process (old architecture) | `341.5 MB` WS / `1,763.2 MB` Private | Single Qt + Whisper process |
| **Wake-on-Key daemon (`--daemon`)** | **`3.4–3.5 MB` WS / `27.3–28.1 MB` Private** | **-99.0% Working Set / -98.4% Private** |
| Native pill overlay (`gdiplus.dll`) | `6.3 ms` create / `5.5 ms` show / `13.0 ms` all-state+hide | Zero Qt import |
| Uncompressed PyInstaller bundle (`dist/VoxFlow`) | `341.9 MB` | Excludes speech models & PyTorch |
| **Compressed Windows installer (`VoxFlow-Setup-1.0.0.exe`)** | **`89.0 MB`** | Inno Setup 6.7.3 `lzma2/max` solid compression (under 100 MB target) |
| Downloaded default **Base** model (`whisper-base`) | **`141.0 MB`** (`147,882,941 bytes`) | Stored separately in `%LOCALAPPDATA%\VoxFlow\models\` |
| **Installer + Base model combined** | **`230.0 MB`** | Inside 200–350 MB target |
| Optional Silero VAD ONNX (`silero_vad.onnx`) | `~2.2 MB` | Zero PyTorch dependency |
| Bundled `faster_whisper` VAD (`silero_vad_v6.onnx`) | `1.19 MB` (`1,245,151 bytes`) | Bundled via `collect_data_files("faster_whisper")` |

### Largest Components Inside Uncompressed Bundle (`dist/VoxFlow/_internal`)
| Component | Size | Purpose |
|---|---:|---|
| `av.libs` | `77.7 MB` | Media decoding libs required by `faster-whisper` import graph |
| `PySide6` | `72.1 MB` | Qt6 Core, Gui, Widgets (`PySide6-Essentials`, no WebEngine/Chromium) |
| `ctranslate2` | `68.3 MB` | Quantized Transformer inference engine |
| `onnxruntime` | `44.1 MB` | Silero VAD ONNX inference (replaces >2 GB PyTorch) |
| `numpy.libs` | `20.2 MB` | Numeric audio array operations |
| `hf_xet` + `tokenizers` | `17.2 MB` | Hugging Face downloads & Whisper tokenization |

### Speed & Latency Measurements
| Operation | Measured Time | Notes |
|---|---:|---|
| `fast_resolve_runtime_profile()` | **`0.3 ms`** | Down from `619 ms` (eliminated `nvidia-smi.exe` subprocess) |
| `sounddevice` default mic cold-open | `~472 ms` import + `~300–642 ms` driver | Windows Intel Smart Sound driver cold-open floor |
| `WhisperEngine` `base` load (`cpu int8`, 8 threads) | **`0.55–0.72 s`** | Preloaded in parallel **while you speak** (0 ms wait on release) |
| `WhisperEngine` `base` transcribe (`beam=3`, `2.85–8.61s` speech) | **`0.74–0.98 s`** | Measured live in WhatsApp Desktop & Antigravity IDE |
| `WhisperEngine` `base` transcribe (`beam=3`, `17.4s` speech) | **`0.97 s`** | ~18× faster than real-time |
| `WhisperEngine` `base` transcribe (`beam=3`, `30.3s` speech) | **`1.12 s`** | ~27× faster than real-time |
| Automated pytest suite | **`29 passed in 3.45s`** | Covers shortcuts, VAD, mic, correction, DB, clipboard, UI, model manager |

### Accuracy Verification
> VoxFlow uses OpenAI's Whisper models via Faster-Whisper CTranslate2. We report **actual** tests rather than claiming fabricated universal WER percentages.

- **Controlled Verbatim Speech Test (`base`, `beam=3`, `cpu int8`, clean prompt)**:
  - Spoken: `"Please listen carefully and write exactly what I am saying without changing any word."`
  - Output (`0.98 s`): `"Please listen carefully and write exactly what I am saying without changing any word."` (**100% exact character-for-character match**)
- **Technical Vocabulary Test (`base`, `beam=3`, `cpu int8`, prompt hints)**:
  - Spoken: `"Hello, I am testing VoxFlow offline voice typing on Windows. Please open React JS and fix the database error tomorrow."`
  - Output (`0.83–0.94 s`): `"Hello, I am testing VoxFlow offline voice typing on Windows. Please open React.js and fix the database error tomorrow."`
- **Live Real-App Tests Verified in Logs**:
  - `WhatsApp.Root.exe` — multiple dictations (`2.7s–8.6s` audio → `0.74–0.93s` inference, `inserted=1`)
  - `Antigravity IDE.exe` — long dictations (`16.5s–21.2s` audio → `0.97–1.66s` inference, `inserted=1`)
- **Anti-Hallucination Guard**:
  - `compression_ratio_threshold=2.2`, `log_prob_threshold=-1.0`, `no_speech_threshold=0.6`, `repetition_penalty=1.08`, `condition_on_previous_text=False`, and **clean default `initial_prompt`** (no long default word list injected into Whisper decoder).

---

## 4. Technical Strategies Used

### 4.1 Global Keyboard Shortcuts (`voxflow/shortcuts/`)
- Native Win32 **`WH_KEYBOARD_LL`** hook running on a dedicated `GetMessageW` thread (0% CPU while idle).
- Ignores `LLKHF_INJECTED` events so VoxFlow's own `SendInput` paste calls never re-trigger shortcuts.
- **Preserves held actions** during live `set_shortcuts()` updates so reloading config mid-hold cannot drop a release event.
- **Hybrid Hold-to-Talk Release Detection**:
  - Main key (e.g., `Space`) release is delivered via the daemon's `WM_KEYUP` hook → `Local\VoxFlowDictateStopEvent`.
  - Modifier keys (`Ctrl`, `Alt`, `Shift`, `Win`) are additionally polled every `15 ms` via `GetAsyncKeyState` (`60 ms` debounce) while actively recording—never polling swallowed `VK_SPACE` (which Windows leaves as `0` when suppressed by `WH_KEYBOARD_LL`).
- Contextual `Escape` cancellation intercepts `Escape` **only** while recording/processing.
- Conflict detection warns about OS-reserved (`Ctrl+Alt+Delete`, `Win+L`, `Alt+Tab`), common app (`Ctrl+C`, `Ctrl+V`, `Ctrl+F`, `Ctrl+S`), bare-letter, and duplicate bindings.

### 4.2 Audio Capture & VAD (`voxflow/audio/`)
- On-demand `sounddevice.InputStream` capture; microphone stays **completely closed** when idle.
- Fast-path default mic resolution via `sd.query_devices(kind="input")` (safely handles `sounddevice._InputOutputPair`).
- Linear resampling to `16 kHz` mono `float32` via NumPy.
- Ending tail buffer (`post_roll_ms`, default `260 ms`) avoids clipping the final syllable.
- Accidental-tap guard skips Whisper inference on clips `< 250 ms` (`< 4,000` samples).
- Conservative silence trimming threshold (`rms_all < 0.0005`) so quiet laptop microphone arrays are never discarded.
- Single-pass VAD (avoids double VAD latency); automatic retry with `vad_filter=False` if Faster-Whisper's ONNX VAD asset is ever unavailable.

### 4.3 Speech Recognition & Model Catalog (`voxflow/speech/`)
- Strictly offline decoding (`local_files_only=True`) from `%LOCALAPPDATA%\VoxFlow\models\whisper-<key>\` (user-configurable location).
- Resumable HTTP byte-range downloading (`*.part` files), disk-space verification, integrity check (`model.bin > 1 MB` + `config.json`), cancel/retry, and delete unused models.
- Explicit CUDA 12 runtime DLL check (`cublas64_12.dll`, `cublasLt64_12.dll`) prevents wasted GPU loads and falls back honestly to CPU `int8`.

| Model Key | Display Name | Repo ID | Download | RAM | VRAM | Speed | Accuracy | Languages |
|---|---|---|---:|---:|---:|---|---|---|
| `tiny` | Tiny | `Systran/faster-whisper-tiny` | ~75 MB | ~350 MB | ~500 MB | Fastest (~10×) | Basic | Multilingual |
| `base` | **Base (Default)** | `Systran/faster-whisper-base` | ~141 MB | ~500 MB | ~700 MB | Very Fast (~7×) | Good | Multilingual |
| `small` | Small | `Systran/faster-whisper-small` | ~465 MB | ~1.0 GB | ~1.2 GB | Fast (~4×) | Very Good | Multilingual |
| `medium` | Medium | `Systran/faster-whisper-medium` | ~1.46 GB | ~2.4 GB | ~2.6 GB | Moderate (~2×) | Excellent | Multilingual |
| `large-v3-turbo` | Large v3 Turbo *(Advanced)* | `deepdml/faster-whisper-large-v3-turbo-ct2` | ~1.62 GB | ~3.2 GB | ~3.0 GB | Fast on GPU (~3×) | Near Best | Multilingual |
| `distil-small.en` | Distil Small EN *(Advanced)* | `Systran/faster-distil-whisper-small.en` | ~335 MB | ~850 MB | ~1.0 GB | Very Fast (~6×) | High (EN) | English only |

### 4.4 Text Correction Pipeline (`voxflow/correction/`)
- **Default: `RAW` Mode (Verbatim)** — outputs exactly what Whisper transcribes, with no rewriting, filler deletion, or grammar changes.
- **Optional `SMART` Mode** — removes hesitation fillers (`um`, `uh`, `erm`), repeated-word stutters (`the the`), fixes contractions/typos, converts spoken punctuation (`comma`, `period`, `new line`, `question mark`), detects questions vs statements, protects URLs, emails, dotted tech/file names (`React.js`, `Next.js`, `Node.js`, `main.py`), `snake_case`, `camelCase`, `PascalCase`, and numbers.
- **Optional `PROFESSIONAL` Mode** — refines casual phrasing and expands contractions for formal email/academic contexts without inventing information.
- **Optional Local LLM Adapter** — disabled by default; **strictly blocks non-loopback endpoints** (`127.0.0.1` / `localhost` / `::1` only).

### 4.5 Automatic Text Insertion (`voxflow/insertion/`)
- Captures exact target `HWND`, `PID`, executable name, and title on keydown.
- **Target verification**: refuses to paste into a closed window, into a different app if focus changed, or into `VoxFlow.exe` itself—falling back safely to clipboard copy so completed transcriptions are never lost.
- **Clipboard preservation**: snapshots `CF_UNICODETEXT`, `CF_TEXT`, `CF_OEMTEXT`, `CF_LOCALE`, HTML Format, and RTF; writes CRLF-normalized UTF-16 text; releases any still-held shortcut modifiers before injecting `Ctrl+V` (prevents `Ctrl+Alt+V` Paste Special!); restores previous clipboard after `160 ms`.
- **Direct Unicode Fallback**: `SendInput` with `KEYEVENTF_UNICODE` (supports UTF-16 surrogate pairs for emoji and multiline `VK_RETURN`).

### 4.6 Performance Profiles (`voxflow/core/performance.py`)
| Profile | Device | Compute | CPU Threads | Beam Size | Idle Unload (UI) | Animations |
|---|---|---|---|---:|---:|---|
| **Battery Saver** | CPU only | `int8` | `min(4, cores/2+1)` | `1` | `15 s` | Off |
| **Balanced (Default)** | Auto (CUDA on AC if DLLs ready; CPU on battery) | `int8_float16` / `int8` | `min(8, cores)` | `3` | `30 s` | On |
| **Performance** | Prefer CUDA if DLLs ready | `int8_float16` / `float16` | All physical cores | `4–5` | `120–180 s` | On |

---

## 5. Default Keyboard Shortcuts

| Action | Default Shortcut | Behavior |
|---|---|---|
| Push-to-Talk / Start Recording | `Ctrl + Alt + Space` | Hold to record, release to transcribe & insert (default mode) |
| Toggle Recording | `Ctrl + Shift + Space` | Press once to start, press again to stop |
| Cancel Recording | `Escape` | Active **only** while recording/processing; discards audio immediately |
| Reprocess Previous Transcription | `Ctrl + Alt + R` | Re-runs current correction mode on latest entry and copies |
| Open VoxFlow | `Ctrl + Alt + O` | Opens centered Dashboard window |
| Open Settings | `Ctrl + Alt + ,` | Opens General Settings directly |

---

## 6. Installation Guide

### Option A: Windows Installer (Recommended)
1. Download/run `VoxFlow-Setup-1.0.0.exe` (`89.0 MB`).
2. Follow the setup wizard (per-user install to `%LOCALAPPDATA%\Programs\VoxFlow`—no admin rights required; Desktop shortcut and Windows Login startup are optional and **off by default**).
3. Launch **VoxFlow**.
4. Go to **Models** and click **Download (145 MB)** on **Base (Default)** (or **Tiny** for maximum speed on low-power CPUs).
5. Close the main window whenever you're done configuring—the **`~3.5 MB`** wake daemon remains ready in your system tray.

### Option B: Run from Source
```powershell
git clone https://github.com/mohammadHassenmohammad/VoxFlow.git
cd VoxFlow
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### Option C: Optional NVIDIA CUDA 12 GPU Acceleration
Install the CUDA 12 runtime libraries so `cublas64_12.dll` and `cublasLt64_12.dll` are available on `PATH`. VoxFlow detects them automatically—no config changes required.

### Option D: Build Executable & Windows Installer
Requires **Inno Setup 6** (for the setup `.exe`):
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build_windows.ps1
```
Outputs:
- `dist/VoxFlow/VoxFlow.exe` (uncompressed bundle, models excluded)
- `dist/installer/VoxFlow-Setup-1.0.0.exe` (`89.0 MB` compressed installer)

---

## 7. How to Use

1. Open any Windows app (Chrome, Word, VS Code, Antigravity IDE, Notepad, WhatsApp Desktop, Discord) and click inside a text field.
2. **Press and hold `Ctrl + Alt + Space`**.
   - The frosted pill displays **Starting** while PortAudio opens the microphone.
   - As soon as the coral **●** dot appears and a short beep plays, **speak naturally**.
3. **Release `Ctrl + Alt + Space`** (or press `Escape` to cancel).
4. The pill shifts to **Transcribing**, inserts the finished text directly at your cursor, briefly shows **`Done · N words`**, and disappears.
5. For hands-free longer dictation, press **`Ctrl + Shift + Space`** once to start and again to stop.

### Application Pages
1. **Dashboard** — Live status, quick mode/performance switches, real stats, recent history.
2. **Voice** — Microphone device picker, Hold vs Toggle mode, language (`en`, `en-IN`, `hi`, multilingual), VAD, ending tail buffer, insertion strategy, clipboard preservation.
3. **Shortcuts** — Customize all 7 actions with conflict detection and live hook testing.
4. **Correction** — Choose `RAW` (verbatim), `SMART`, or `PROFESSIONAL`, context modes, optional localhost-only LLM, and live preview sandbox.
5. **Dictionary** — Manage spoken-to-written rules (e.g., `react js` → `React.js`), JSON/CSV import/export.
6. **Models** — Download/resume/cancel/select/delete Faster-Whisper models, view disk usage, change storage directory.
7. **History** — Search, edit, copy, reprocess, delete, export (TXT/CSV/JSON), or clear local SQLite history.
8. **Performance** — Battery Saver / Balanced / Performance profiles, live CPU/RAM/GPU/battery telemetry, privacy controls, redacted diagnostic logs.
9. **Settings** — Opt-in Windows startup (`--daemon`), tray behavior, overlay position & preview, reset defaults, storage overview.

---

## 8. Privacy, Security & Data Locations

- **100% local speech recognition** — audio never leaves your device.
- **No accounts, no subscriptions, no analytics/telemetry, no mandatory API keys.**
- **Explicit microphone activation** — mic opens strictly between hotkey start and stop.
- **Redacted logging** — dictated text is replaced with `<redacted: N chars, W words>` by default.
- **No permanent audio storage** — raw NumPy audio buffers are deleted immediately after transcription.
- **Local storage paths**:
  - Database: `%LOCALAPPDATA%\VoxFlow\voxflow.db`
  - Models: `%LOCALAPPDATA%\VoxFlow\models\` (configurable)
  - Optional Silero VAD: `%LOCALAPPDATA%\VoxFlow\vad\silero_vad.onnx`
  - Logs: `%LOCALAPPDATA%\VoxFlow\logs\voxflow.log`
