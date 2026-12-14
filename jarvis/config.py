"""Central configuration and path definitions for Jarvis Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration for paths, NLP thresholds, and local LLM."""

    project_root: Path
    high_confidence_threshold: float = 0.65
    low_confidence_threshold: float = 0.40
    ollama_base_url: str = "http://127.0.0.1:11434"
    preferred_ollama_models: tuple[str, ...] = (
        "llama3.2:1b",
        "qwen2.5:1.5b",
        "gemma2:2b",
        "phi3:mini",
        "llama3.2:3b",
    )
    whisper_model_size: str = "base.en"

    @property
    def data_dir(self) -> Path:
        return self.project_root / "data"

    @property
    def intents_path(self) -> Path:
        return self.data_dir / "intents.json"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    @property
    def models_dir(self) -> Path:
        return self.project_root / "models"

    @property
    def screenshots_dir(self) -> Path:
        return Path.home() / "Pictures" / "Jarvis Screenshots"
