# VoxFlow Troubleshooting Guide

## 1. Microphone Issues

- **"No microphone detected"**
  - Confirm your headset or laptop microphone is enabled in **Windows Settings → System → Sound → Input**.
  - Click **Refresh** in **Voice Settings → Input Microphone**.
- **"Microphone permission was denied"**
  - Open **Windows Settings → Privacy & Security → Microphone**.
  - Enable **Microphone access** and **Let desktop apps access your microphone**.
- **First or last word gets cut off**
  - Hold the shortcut a fraction of a second before speaking.
  - Increase **Ending Tail Buffer** (`post_roll_ms`) in **Voice Settings** (default `350 ms`, try `500 ms`).

---

## 2. Speech Model & Download Issues

- **"Speech model 'base' is not installed"**
  - Open **Model Manager** and download **Base (~145 MB)**. Models are kept out of the installer intentionally to keep initial install size small.
- **Download interrupted**
  - Partial `.part` files are preserved; clicking **Download** again resumes where it stopped.
  - Check available disk space in the Model Manager storage summary card.
- **Want to store models on another drive (e.g. D:)**
  - Use **Model Manager → Change Location**.

---

## 3. GPU / NVIDIA CUDA Fallback

- VoxFlow detects NVIDIA GPUs and checks `ctranslate2.get_cuda_device_count()`.
- If `nvidia-smi` sees your RTX 3050 but **Performance & Privacy** shows **CPU int8 fallback**, verify CUDA 12 / cuDNN 9 runtime libraries are available for CTranslate2 (`cublas64_12.dll`, `cudnn64_9.dll`).
- Even without CUDA, `tiny`, `base`, and `small` run fast in quantized `int8` CPU mode on an Intel Core i5 with low battery impact.
- Note: **Balanced** mode intentionally runs on **CPU int8** while unplugged on battery power to avoid waking the discrete NVIDIA GPU. Switch to **Performance** mode if you want CUDA on battery.

---

## 4. Global Shortcuts Not Firing

- **Elevated (Administrator) target apps**
  - Windows UIPI blocks low-level hooks from intercepting/sending keys into apps running as Administrator if VoxFlow runs as a standard user.
- **Shortcut conflict**
  - Open **Keyboard Shortcuts** and use **Start Listening Test**.
  - Avoid OS-reserved combos like `Win+L`, `Ctrl+Alt+Delete`, `Alt+Tab`, or common editor keys like `Ctrl+C`, `Ctrl+V`, `Ctrl+F`.
  - Recommended reliable combos: `Ctrl+Alt+Space`, `Ctrl+Shift+Space`, `Ctrl+Alt+V`.

---

## 5. Automatic Text Insertion Issues

- **Text says "Copied to clipboard" instead of pasting**
  - This happens intentionally when focus moved away from the original target app during transcription, preventing VoxFlow from typing into the wrong window. Simply press `Ctrl+V` where you want it.
- **Slow apps miss the paste before clipboard restore**
  - Increase **Clipboard Restore Delay** in **Voice Settings** (e.g., from `220 ms` to `400 ms`).
- **Apps that block `Ctrl+V`**
  - Switch **Insertion Strategy** to **Direct Unicode Typing (SendInput)** in **Voice Settings**.
- **Unicode / Emoji / Indian scripts**
  - Both Clipboard Paste (`CF_UNICODETEXT`) and Direct Unicode Typing (`KEYEVENTF_UNICODE` with UTF-16 surrogate pairs) support full Unicode and multiline text.

---

## 6. Battery & Memory Optimization

- Switch to **Battery Saver** mode in **Performance & Privacy**.
- Use the **Tiny (~75 MB)** or **Base (~145 MB)** model.
- Keep **Idle Model Unload Timer** enabled (e.g., `90 s` in Battery Saver) so VoxFlow frees RAM/VRAM whenever you stop dictating.
- Use **Unload Model Now** to immediately reclaim memory.

