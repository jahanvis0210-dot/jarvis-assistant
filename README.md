# JARVIS — AI Desktop Assistant

A modular Python desktop voice & command assistant built as a **BTech CSDS** project. It combines **hands-free wake-word speech recognition** (`Vosk` + `faster-whisper`), a **scikit-learn Hybrid NLP classifier** (`TF-IDF` + `LogisticRegression` + cosine OOD gating), **SQLite persistence**, **Windows OS/app/file/media automation**, and an **online Chrome Q&A pipeline**.

---

## Documentation Sequence
1. **[Product Requirements Document (PRD.md)](PRD.md)** — Goals, functional/non-functional requirements, safety boundaries, and acceptance criteria.
2. **[System Flowcharts (FLOWCHART.md)](FLOWCHART.md)** — Detailed Mermaid diagrams for the NLP decision pipeline and hands-free wake-word sequence.
3. **This Guide ([README.md](README.md))** — Architecture overview, setup instructions, supported voice/text commands, and testing.

---

## High-Level Flow

```mermaid
flowchart LR
    V["Voice ('Hey Jarvis') / Text"] --> N["Hybrid NLP (TF-IDF + LogReg)"]
    N --> R{"Routing & Thresholds"}
    R -- "open / play" --> OS["Apps, Files, Folders, YT Channels, Spotify"]
    R -- ">= 65% Confidence" --> SK["OS, Notes, Reminders, Alarms, Media"]
    R -- "Question / Math" --> QA["Math AST / Ollama / Wiki + ddgs + Chrome"]
    R -- "40% - 64.9%" --> CF["Confirmation Prompt"]
    R -- "< 40%" --> LG["SQLite Unknown Log"]
    OS & SK & QA --> UI["Commands & Actions Page + pyttsx3 Speech"]
```

---

## Key Features
- **Clean Executive Split Studio UI ([jarvis/ui.py](jarvis/ui.py)):**
  - **Assistant Home** stays clean before and after running commands.
  - **Commands & Actions** displays all executed commands, action badges, responses, **Copy**, and **Speak** controls.
  - **Notes & Reminders** and **Alarms & History** provide interactive SQLite-backed management (`data/jarvis.db`).
  - Collapsible **NLP Drawer** shows live Confidence %, LogReg/Cosine breakdown, Top-3 Candidate Intents, and Pinned Reminders.
- **Hands-Free + Push-to-Talk Voice I/O ([jarvis/voice_io.py](jarvis/voice_io.py)):**
  - Streaming `"Jarvis"` / `"Hey Jarvis"` wake-word listener (`Vosk`) paired with `faster-whisper` (`base.en`, CPU `int8`) and adaptive microphone gain normalization.
  - Thread-safe `pyttsx3` Windows SAPI5 speech output with echo suppression.
- **Universal Launcher & Skills ([jarvis/skills/](jarvis/skills/)):**
  - **Apps & Folders:** Opens installed Windows apps (`LM Studio`, `Microsoft Teams`, `Excel`, `VS Code`, `Notepad`, `Zoom`, `WhatsApp`, `Spotify`, etc.) via `Get-StartApps`, registry `App Paths`, and `.lnk` shortcuts, plus `Documents`, `Downloads`, `Desktop`, and custom subfolders.
  - **Specific Files:** Opens exact or latest files from `Downloads` / `Documents` / `Desktop` (e.g., `"open resume.pdf from downloads"`).
  - **YouTube & Spotify:** Opens specific YouTube channel homepages (`"open Apna College on YouTube"`) or videos (`"play lofi beats on YouTube"`), and opens singers directly in Spotify (`"play Arijit Singh on Spotify"`) using Wikidata `P1902`.
  - **Online Q&A & Math ([jarvis/llm_fallback.py](jarvis/llm_fallback.py)):** Solves spoken math safely via AST, queries local Ollama if running, or fetches concise answers from Wikipedia / DuckDuckGo / `ddgs` while opening Google search in Chrome.

---

## Project Structure

```text
jarvis-assistant/
├── PRD.md                     # Product Requirements Document
├── FLOWCHART.md               # Mermaid architecture & sequence diagrams
├── README.md                  # Project overview & setup guide
├── main.py                    # Single-instance entrypoint (--minimized support)
├── setup_models.py            # Downloads & caches faster-whisper (base.en)
├── create_shortcut.py         # Desktop shortcut & Windows Startup auto-start helper
├── requirements.txt           # Pinned Python dependencies
├── data/
│   └── intents.json           # NLP intent dataset
├── jarvis/
│   ├── config.py              # Paths, thresholds, and model settings
│   ├── nlp_engine.py          # TF-IDF + LogisticRegression + Cosine OOD gate
│   ├── llm_fallback.py        # Math AST, local Ollama, and online Wiki/ddgs Q&A
│   ├── storage.py             # SQLite persistence (notes, reminders, alarms, logs)
│   ├── voice_io.py            # Vosk wake-word + faster-whisper STT + pyttsx3 TTS
│   ├── assistant.py           # Core command orchestrator & threshold router
│   ├── ui.py                  # Executive Split Studio CustomTkinter UI
│   └── skills/
│       ├── __init__.py        # Skill registry & Chrome helpers
│       ├── os_control.py      # Apps, files, folders, YouTube, Spotify, volume/brightness
│       ├── productivity.py    # Clock, date, SQLite notes, reminders, and alarms
│       └── media_utils.py     # Media keys, local music, clipboard, and jokes
└── tests/
    └── test_jarvis_assistant.py
```

---

## Setup & Usage

1. **Create & activate virtual environment, then install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip.exe install -r requirements.txt
   ```
2. **Download the speech model once (`faster-whisper base.en`):**
   ```powershell
   .\.venv\Scripts\python.exe setup_models.py
   ```
3. **Launch Jarvis:**
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
   *(Optional: run `.\.venv\Scripts\python.exe create_shortcut.py --install-autostart` to start Jarvis minimized at Windows login.)*

---

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
