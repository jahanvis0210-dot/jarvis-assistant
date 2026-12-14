# Product Requirements Document (PRD): JARVIS AI Desktop Assistant

## 1. Executive Summary
**JARVIS AI Desktop Assistant** is a Python-based Windows desktop voice and command assistant built for a BTech CSDS (Computer Science & Data Science) project. It combines a lightweight local NLP intent classifier (`scikit-learn`), hands-free wake-word speech recognition (`Vosk` + `faster-whisper`), safe Windows OS/media/file automation, SQLite persistence, and an online question-answering pipeline backed by Google Chrome.

---

## 2. Problem Statement
Most beginner voice assistants either rely entirely on fragile `if-else` keyword rules or depend on paid cloud LLM APIs for every single action. Students and everyday desktop users need an assistant that:
- Executes local desktop commands quickly with explainable NLP confidence scores.
- Supports hands-free voice operation (*"Hey Jarvis..."*) as well as a reliable text fallback.
- Answers open-ended questions directly with concise solutions while opening Google in Chrome.
- Keeps the landing interface clean and distraction-free while logging actions and history on dedicated pages.

---

## 3. Target User & Operating Environment
- **Primary User:** BTech CSDS student / Windows 11 laptop user (~8 GB RAM, CPU-only inference).
- **Platform:** Windows 10/11 (`Python 3.14`), virtual environment `.venv`.

---

## 4. Functional Requirements

| ID | Feature | Description | Implementation |
| :--- | :--- | :--- | :--- |
| **FR-1** | **Hands-Free Voice & Text Input** | Support continuous `"Jarvis"` / `"Hey Jarvis"` wake-word detection (`Vosk`), manual microphone capture (`faster-whisper base.en` with adaptive gain normalization), and a text command bar. | [voice_io.py](jarvis/voice_io.py) |
| **FR-2** | **Hybrid NLP Intent Classifier** | Classify commands using `TfidfVectorizer (1-2 grams)` + `LogisticRegression` + cosine/content-word OOD gating with confidence thresholds: `>= 65%` auto-execute, `40%–64.9%` ask confirmation, `< 40%` fallback/unknown. | [nlp_engine.py](jarvis/nlp_engine.py), [intents.json](data/intents.json) |
| **FR-3** | **Online Q&A + Math + Chrome** | Evaluate spoken math safely via Python AST, query local Ollama if active, or fetch concise answers from Wikipedia / DuckDuckGo / `ddgs` while opening Google search in Chrome. | [llm_fallback.py](jarvis/llm_fallback.py) |
| **FR-4** | **Universal App, File & Media Control** | Launch installed Windows apps (`Get-StartApps`, `App Paths` registry, `.lnk` shortcuts, protocol URIs), open folders & specific files in `Downloads`/`Documents`/`Desktop`, open YouTube channel homepages/videos, open Spotify artists via Wikidata `P1902`, control volume/brightness/media keys, and capture screenshots. | [os_control.py](jarvis/skills/os_control.py), [media_utils.py](jarvis/skills/media_utils.py) |
| **FR-5** | **SQLite Persistence & Alarms** | Store notes, reminders, alarms (with 5-second background trigger), clipboard history, command history, and unknown commands in `data/jarvis.db`. | [storage.py](jarvis/storage.py), [productivity.py](jarvis/skills/productivity.py) |
| **FR-6** | **Executive Split UI & Auto-Start** | Keep the `Assistant Home` landing page completely uncluttered before and after commands; display executed commands, replies, Copy/Speak buttons on `Commands & Actions`; provide interactive `Notes & Reminders`, `Alarms & History`, `NLP Architecture`, a collapsible `NLP Drawer`, and `--minimized` Windows startup launch. | [ui.py](jarvis/ui.py), [main.py](main.py), [create_shortcut.py](create_shortcut.py) |

---

## 5. Non-Functional & Safety Requirements
1. **Safe Execution:** No `subprocess(..., shell=True)`. File and folder operations are scoped to standard user directories (`Downloads`, `Documents`, `Desktop`, `Pictures`, `Music`, `Videos`, and the project directory). Math evaluation uses `ast.parse` allowlisted operators rather than `eval()`.
2. **Thread-Safe TTS:** `OfflineSpeaker` uses a dedicated worker thread creating a fresh `pyttsx3` SAPI5 engine per utterance with echo-suppression flags so wake-word listening does not self-trigger.
3. **Repository Hygiene:** `.gitignore` excludes `.venv/`, `models/`, `data/*.db`, `data/apps_cache.json`, `logs/`, and `__pycache__/`.

---

## 6. Verification & Success Criteria
- Automated test suite (`tests/test_jarvis_assistant.py`) covers NLP thresholds, confirmation flow, SQLite CRUD + alarms, OS/media/clipboard skills, universal app/file/YouTube/Spotify resolution, UI smoke rendering, and audio normalization (`13` passing tests).
