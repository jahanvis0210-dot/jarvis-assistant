# System Architecture & Mermaid Flowcharts

This document illustrates the runtime pipeline of **JARVIS AI Desktop Assistant** in sequence:

1. **Command Processing & NLP Decision Pipeline**
2. **Hands-Free Wake Word & Voice Echo Suppression Flow**

---

## 1. Command Processing & Hybrid Routing Pipeline

```mermaid
flowchart TD
    A["Input: Hands-Free Voice / Mic Button / Text Bar"] --> B["strip_wake_word()"]
    B --> C{"Pending Confirmation?"}
    C -- "Yes / No reply" --> D["Execute or Cancel Pending Action"]
    C -- "New Command" --> E["IntentClassifier.predict() (TF-IDF + LogReg + Cosine Gate)"]

    E --> F{"Universal open/play fast-path?"}
    F -- "Apps, Files, Folders, YT, Spotify" --> G["OSControlSkills (StartApps / Downloads / Chrome / Spotify)"]
    F -- "No" --> H{"Confidence >= 65%?"}

    H -- "Yes" --> I["SkillRegistry.execute() (OS / Productivity / Media / Q&A)"]
    H -- "No" --> J{"General Question or Math?"}

    J -- "Yes" --> K["LocalLLMClient (Math AST -> Ollama -> Wiki/DDG/ddgs + Chrome)"]
    J -- "No" --> L{"Confidence 40% - 64.9%?"}

    L -- "Yes" --> M["Show Confirmation Prompt ('Did you mean ...?')"]
    L -- "No (< 40%)" --> N["Log to SQLite unknown_commands"]

    G --> O["Log to SQLite command_history"]
    I --> O
    K --> O
    D --> O
    O --> P["Render Card on 'Commands & Actions' Page (Keep Home Clean)"]
    P --> Q["Speak Reply via OfflineSpeaker (pyttsx3)"]
```

---

## 2. Hands-Free Wake Word & Voice Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant M as Microphone (sounddevice)
    participant V as Vosk Wake Listener
    participant W as faster-whisper (base.en)
    participant J as JarvisAssistant
    participant T as OfflineSpeaker (pyttsx3)

    U->>M: Speaks "Hey Jarvis, open Excel"
    M->>V: 16kHz audio stream + 1.8s ring buffer
    V-->>U: Plays subtle chime (Beep)
    M->>W: Sends pre-wake buffer + post-wake audio (normalized)
    W-->>J: Transcript: "Hey Jarvis, open Excel."
    J->>J: Strip wake prefix & punctuation -> "open Excel"
    J->>J: Resolve AppID via Windows StartApps
    J-->>T: Queue reply "Opening Excel."
    Note over T,V: Wake listener pauses during speech + 0.6s echo tail
    T-->>U: Speaks reply aloud
```
