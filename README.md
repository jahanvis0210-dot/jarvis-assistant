# JARVIS — 100% Offline Desktop AI Assistant

Full modular BTech CSDS project featuring **Hybrid NLP + Local Mini-LLM**, **faster-whisper / Vosk offline STT**, **SQLite memory**, and **safe Windows OS/media/productivity skills**.

## Architecture
- **Hybrid Brain:**
  - `scikit-learn` (`TfidfVectorizer` + `LogisticRegression` + cosine/content-word OOD gate) handles desktop intents in milliseconds with a calibrated **0%–100% Confidence Score** (`>= 65%` auto-execute, `40%–64.9%` confirmation, `< 40%` fallback).
  - **Optional Local Mini-LLM (`Ollama`):** Informational questions (or `ask_llm` intents) route locally to `http://127.0.0.1:11434` (prefers compact 1B–3B models like `llama3.2:1b` / `qwen2.5:1.5b` suited for 8 GB RAM).
- **Offline Voice I/O (`jarvis/voice_io.py`):**
  - **STT:** `faster-whisper` (`tiny.en`, CPU `int8`) with automatic fallback to local `vosk` models (`models/` or `../jarvis-demo/models`).
  - **TTS:** Thread-safe `pyttsx3` Windows SAPI5 engine (fresh instance per utterance).
- **SQLite Persistence (`jarvis/storage.py` -> `data/jarvis.db`):** Notes, Reminders, Alarms (with live 5s alarm trigger), Clipboard History, Command History, and Unknown Commands.
- **Modular Skills (`jarvis/skills/`):**
  - `os_control.py`: Volume up/down/mute, brightness up/down, screenshots (`~/Pictures/Jarvis Screenshots`), Chrome, VS Code, Notepad, Calculator, safe user folders, Google/YouTube search, `psutil` diagnostics.
  - `productivity.py`: Local clock/date, SQLite notes, reminders, and alarms (`"set alarm in 5 minutes"` or `"set alarm for 7:30 pm"`).
  - `media_utils.py`: Media play/pause/next/previous keys, local Music playback, clipboard read/save, jokes.

## Setup & Usage
1. **(Optional, once) Cache `faster-whisper` `tiny.en` (~75 MB) for high-accuracy offline STT:**
   ```powershell
   .\.venv\Scripts\python.exe setup_models.py
   ```
   *(If skipped, Jarvis automatically uses any cached Vosk model or Text Command mode.)*
2. **(Optional) Enable Local Mini-LLM Q&A via Ollama:**
   ```powershell
   ollama pull llama3.2:1b
   ```
3. **Launch Jarvis:**
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
   Or create a **`Ctrl + Alt + J`** Windows Desktop shortcut (windowless launch via `pythonw.exe`):
   ```powershell
   .\.venv\Scripts\python.exe create_shortcut.py
   ```
4. **Run Automated Tests:**
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
