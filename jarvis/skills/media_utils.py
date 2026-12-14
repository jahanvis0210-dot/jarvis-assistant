"""Media playback, local audio, clipboard history, and offline utility skills."""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path

import pyperclip

from jarvis.skills import ActionResult, send_windows_vk
from jarvis.storage import JarvisStorage

try:
    import pyjokes
except ImportError:  # pragma: no cover
    pyjokes = None

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

OFFLINE_JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "There are only 10 kinds of people in the world: those who understand binary and those who do not.",
    "Why did the neural network go to therapy? Too many unresolved layers.",
]


class MediaAndUtilitySkills:
    """Media key controls, local music playback, clipboard manager, and offline help."""

    def __init__(self, storage: JarvisStorage, dry_run: bool = False) -> None:
        self.storage = storage
        self.dry_run = dry_run

    def handlers(self) -> dict[str, callable]:
        return {
            "media_play_pause": self.media_play_pause,
            "media_next": self.media_next,
            "media_previous": self.media_previous,
            "play_music": self.play_music,
            "clipboard_read": self.clipboard_read,
            "clipboard_save": self.clipboard_save,
            "tell_joke": self.tell_joke,
            "help_capabilities": self.help_capabilities,
        }

    def media_play_pause(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_MEDIA_PLAY_PAUSE)
        return ActionResult("Media Play/Pause Key", "Toggled media playback.")

    def media_next(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_MEDIA_NEXT_TRACK)
        return ActionResult("Media Next Track Key", "Skipped to the next track.")

    def media_previous(self, _command: str) -> ActionResult:
        if not self.dry_run and os.name == "nt":
            send_windows_vk(VK_MEDIA_PREV_TRACK)
        return ActionResult("Media Previous Track Key", "Returned to the previous track.")

    def play_music(self, _command: str) -> ActionResult:
        music_dir = Path.home() / "Music"
        audio_exts = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
        tracks = (
            [p for p in music_dir.iterdir() if p.is_file() and p.suffix.lower() in audio_exts]
            if music_dir.exists()
            else []
        )
        if not tracks:
            return ActionResult(
                "Local Music Check",
                "No .mp3 or .wav files found in your Music folder. Add a track there for offline playback.",
                executed=False,
            )
        track = tracks[0]
        if not self.dry_run:
            if os.name == "nt":
                os.startfile(str(track))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(track)], shell=False)
        return ActionResult(f"Play Local Audio ({track.name})", f"Playing {track.name}.")

    def clipboard_read(self, _command: str) -> ActionResult:
        try:
            content = pyperclip.paste().strip()
        except Exception as exc:
            return ActionResult("Clipboard Read", f"Could not read clipboard: {exc}", executed=False)
        if not content:
            return ActionResult("Clipboard Read", "Your clipboard is currently empty.")
        preview = content if len(content) <= 140 else content[:137] + "..."
        return ActionResult("Read Clipboard", f"Clipboard contains: {preview}")

    def clipboard_save(self, _command: str) -> ActionResult:
        try:
            content = pyperclip.paste().strip()
        except Exception as exc:
            return ActionResult("Clipboard Save", f"Could not access clipboard: {exc}", executed=False)
        if not content:
            history = self.storage.list_clipboard(limit=3)
            if not history:
                return ActionResult("Clipboard History", "Clipboard is empty and no history is saved yet.")
            items = " | ".join(f"#{cid}: {txt[:40]}" for cid, txt, _ in history)
            return ActionResult("Clipboard History", f"Saved clipboard items: {items}")
        cid = self.storage.save_clipboard(content)
        preview = content if len(content) <= 80 else content[:77] + "..."
        return ActionResult(f"Saved Clipboard #{cid} (SQLite)", f"Saved to clipboard history: '{preview}'.")

    def tell_joke(self, _command: str) -> ActionResult:
        joke = pyjokes.get_joke() if pyjokes is not None else random.choice(OFFLINE_JOKES)
        return ActionResult("Offline Programming Joke", joke)

    def help_capabilities(self, _command: str) -> ActionResult:
        return ActionResult(
            "Capabilities Summary",
            (
                "I run 100% locally. Try: check battery, volume up/down, brightness up/down, "
                "take a screenshot, take a note, remind me to..., set alarm in 5 minutes, "
                "pause music, read clipboard, open VS Code, or ask a CS question via Ollama."
            ),
        )
