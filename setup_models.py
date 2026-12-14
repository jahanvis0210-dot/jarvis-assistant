"""One-time model setup helper to cache faster-whisper (tiny.en) and/or Vosk offline STT models."""

from __future__ import annotations

from pathlib import Path

from jarvis.config import AppConfig


def setup_faster_whisper(models_dir: Path, model_size: str = "tiny.en") -> Path:
    """Download and cache the faster-whisper CTranslate2 model under models/whisper."""
    from faster_whisper import WhisperModel

    whisper_dir = models_dir / "whisper"
    whisper_dir.mkdir(parents=True, exist_ok=True)
    print(f"Downloading / verifying faster-whisper '{model_size}' into: {whisper_dir}")
    WhisperModel(model_size, device="cpu", compute_type="int8", download_root=str(whisper_dir))
    print("faster-whisper offline model ready!")
    return whisper_dir


if __name__ == "__main__":
    cfg = AppConfig(project_root=Path(__file__).resolve().parent)
    setup_faster_whisper(cfg.models_dir, cfg.whisper_model_size)
