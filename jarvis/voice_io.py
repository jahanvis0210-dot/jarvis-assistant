"""Offline Voice I/O: faster-whisper / Vosk STT with adaptive AGC + reliable pyttsx3 TTS."""

from __future__ import annotations

import json
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pyttsx3
import sounddevice as sd
import speech_recognition as sr

WHISPER_COMMAND_PROMPT = (
    "Jarvis desktop command: check my battery, CPU and RAM status, what time is it, "
    "open Google, open Chrome, open YouTube, open WhatsApp, open Spotify, open settings, "
    "open file explorer, open documents, open folders, open LM Studio, open Microsoft Teams, "
    "open Excel, open Word, open PowerPoint, open Antigravity, open Zoom, open AnyDesk, "
    "open calculator, open notepad, open VS Code, open downloads folder, "
    "open file from downloads, open latest file from downloads, "
    "take a screenshot, take ss, volume up, volume down, mute volume, brightness up, brightness down, "
    "take a note, read my notes, remind me, set alarm, pause music, next track, read clipboard, "
    "play Arijit Singh on Spotify, open Apna College on YouTube, "
    "search Google, search YouTube, what do you mean by democracy."
)


@dataclass(frozen=True)
class VoiceListenResult:
    success: bool
    text: str
    backend: str = ""
    error: str = ""


class OfflineSpeaker:
    """Thread-safe pyttsx3 speaker creating a fresh SAPI5 engine per utterance."""

    def __init__(self, rate: int = 180) -> None:
        self.enabled = True
        self.is_speaking = False
        self.last_finished_at = 0.0
        self._rate = rate
        self._queue: queue.Queue[Optional[str]] = queue.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _speak_once(self, text: str) -> None:
        engine = None
        try:
            if hasattr(pyttsx3, "_activeEngines"):
                pyttsx3._activeEngines.clear()
            engine = pyttsx3.init()
            engine.setProperty("rate", self._rate)
            engine.say(text)
            engine.runAndWait()
        finally:
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass

    def _worker(self) -> None:
        com_initialized = False
        try:
            import pythoncom  # type: ignore

            pythoncom.CoInitialize()
            com_initialized = True
        except Exception:
            pass

        try:
            while True:
                text = self._queue.get()
                if text is None:
                    break
                if self.enabled and text.strip():
                    self.is_speaking = True
                    try:
                        self._speak_once(text)
                    except Exception:
                        try:
                            import win32com.client  # type: ignore

                            win32com.client.Dispatch("SAPI.SpVoice").Speak(text)
                        except Exception:
                            pass
                    finally:
                        self.is_speaking = False
                        self.last_finished_at = time.monotonic()
                self._queue.task_done()
        finally:
            if com_initialized:
                try:
                    import pythoncom  # type: ignore

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def speak(self, text: str) -> None:
        if not self.enabled or not text.strip():
            return
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
        self._queue.put(text)

    def shutdown(self) -> None:
        self._queue.put(None)


def _find_whisper_cache(models_root: Path) -> Optional[Path]:
    whisper_dir = models_root / "whisper"
    if whisper_dir.is_dir() and any(whisper_dir.iterdir()):
        return whisper_dir
    return None


def _find_vosk_dir(models_root: Path) -> Optional[Path]:
    candidates = [models_root]
    sibling_demo = models_root.parent.parent / "jarvis-demo" / "models"
    if sibling_demo.is_dir():
        candidates.append(sibling_demo)
    for root in candidates:
        if not root.is_dir():
            continue
        preferred = root / "vosk-model-small-en-us-0.15"
        if preferred.is_dir():
            return preferred
        for child in sorted(root.iterdir()):
            if child.is_dir() and child.name.startswith("vosk-model"):
                return child
    return None


def normalize_audio(audio_f32: np.ndarray) -> np.ndarray:
    """Remove DC offset and gently boost quiet laptop microphones for cleaner STT."""
    if audio_f32.size == 0:
        return audio_f32
    centered = audio_f32 - float(np.mean(audio_f32))
    peak = float(np.max(np.abs(centered)))
    # Only amplify when actual signal exists above pure mic floor
    if peak > 0.008:
        gain = min(8.0, 0.75 / peak)
        centered = np.clip(centered * gain, -1.0, 1.0)
    return centered.astype(np.float32)


class OfflineVoiceListener:
    """Captures microphone audio with manual stop + adaptive AGC and transcribes locally."""

    def __init__(
        self,
        models_root: Path,
        whisper_model_size: str = "base.en",
        sample_rate: int = 16000,
    ) -> None:
        self.models_root = Path(models_root)
        self.whisper_model_size = whisper_model_size
        self.sample_rate = sample_rate
        self.recognizer = sr.Recognizer()
        self._whisper_model = None
        self._vosk_model = None
        self._vosk_dir: Optional[Path] = None

    def available_backend(self) -> str:
        """Return 'faster-whisper', 'vosk', or 'none' based on locally cached models."""
        try:
            import faster_whisper  # noqa: F401

            if _find_whisper_cache(self.models_root) is not None:
                return "faster-whisper"
        except ImportError:
            pass
        if _find_vosk_dir(self.models_root) is not None:
            return "vosk"
        return "none"

    def preload(self) -> None:
        """Warm up the offline STT model in memory so first speech recognition is instant."""
        backend = self.available_backend()
        if backend == "faster-whisper":
            self._ensure_whisper_model()
        elif backend == "vosk":
            self._ensure_vosk_model()

    def _ensure_whisper_model(self):
        from faster_whisper import WhisperModel

        if self._whisper_model is None:
            cache_dir = _find_whisper_cache(self.models_root) or (self.models_root / "whisper")
            self._whisper_model = WhisperModel(
                self.whisper_model_size,
                device="cpu",
                compute_type="int8",
                download_root=str(cache_dir),
                local_files_only=True,
            )
        return self._whisper_model

    def _ensure_vosk_model(self):
        from vosk import Model, SetLogLevel

        vosk_dir = _find_vosk_dir(self.models_root)
        if vosk_dir is None:
            raise FileNotFoundError("No offline Vosk model found.")
        if self._vosk_model is None or self._vosk_dir != vosk_dir:
            SetLogLevel(-1)
            self._vosk_model = Model(str(vosk_dir))
            self._vosk_dir = vosk_dir
        return self._vosk_model

    def _capture_audio_float32(
        self,
        max_seconds: float = 7.5,
        stop_event: Optional[threading.Event] = None,
    ) -> np.ndarray:
        """Record mono 16kHz float32 audio with adaptive noise floor and optional early stop."""
        device_rate = self.sample_rate
        try:
            sd.check_input_settings(samplerate=self.sample_rate, channels=1, dtype="int16")
        except Exception:
            dev_info = sd.query_devices(kind="input")
            device_rate = int(dev_info.get("default_samplerate", 44100))

        chunk_samples = int(device_rate * 0.1)
        frames: list[np.ndarray] = []
        ambient_samples: list[float] = []
        heard_speech = False
        silent_chunks = 0
        max_chunks = int(max_seconds / 0.1)
        silence_limit = 14  # 1.4s pause after speaking before auto-stop

        with sd.InputStream(
            samplerate=device_rate,
            channels=1,
            dtype="int16",
            blocksize=chunk_samples,
        ) as stream:
            start_time = time.monotonic()
            for idx in range(max_chunks):
                if stop_event is not None and stop_event.is_set():
                    break
                data, _ = stream.read(chunk_samples)
                frames.append(data.copy())
                rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
                if idx < 2:
                    ambient_samples.append(rms)
                    continue
                ambient_floor = float(np.mean(ambient_samples)) if ambient_samples else 80.0
                speech_threshold = max(90.0, min(ambient_floor * 1.8, 900.0))
                if rms > speech_threshold:
                    heard_speech = True
                    silent_chunks = 0
                elif heard_speech:
                    silent_chunks += 1
                    if silent_chunks >= silence_limit:
                        break
                elif time.monotonic() - start_time > 5.0 and not heard_speech:
                    break

        if not frames:
            return np.array([], dtype=np.float32)

        audio_i16 = np.concatenate(frames, axis=0).flatten()
        if device_rate != self.sample_rate and len(audio_i16) > 0:
            target_len = int(len(audio_i16) * self.sample_rate / device_rate)
            x_old = np.linspace(0, 1, num=len(audio_i16), endpoint=False)
            x_new = np.linspace(0, 1, num=target_len, endpoint=False)
            audio_i16 = np.interp(x_new, x_old, audio_i16.astype(np.float32)).astype(np.int16)

        return normalize_audio(audio_i16.astype(np.float32) / 32768.0)

    def _transcribe_whisper(self, audio_f32: np.ndarray) -> str:
        model = self._ensure_whisper_model()
        segments, _ = model.transcribe(
            audio_f32,
            language="en",
            beam_size=5,
            condition_on_previous_text=False,
            initial_prompt=WHISPER_COMMAND_PROMPT,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()

    def _transcribe_vosk(self, audio_f32: np.ndarray) -> str:
        from vosk import KaldiRecognizer

        model = self._ensure_vosk_model()
        pcm_bytes = np.clip(audio_f32 * 32767.0, -32768, 32767).astype(np.int16).tobytes()
        rec = KaldiRecognizer(model, self.sample_rate)
        rec.AcceptWaveform(pcm_bytes)
        payload = json.loads(rec.FinalResult())
        return payload.get("text", "").strip()

    def listen_once(
        self,
        stop_event: Optional[threading.Event] = None,
        on_stage: Optional[Callable[[str], None]] = None,
    ) -> VoiceListenResult:
        backend = self.available_backend()
        if backend == "none":
            return VoiceListenResult(
                success=False,
                text="",
                error=(
                    "No offline speech model cached yet. Run 'python setup_models.py' once "
                    "(or use Text Command mode)."
                ),
            )

        try:
            if on_stage:
                on_stage("listening")
            audio_f32 = self._capture_audio_float32(stop_event=stop_event)
            if audio_f32.size == 0 or float(np.max(np.abs(audio_f32))) < 0.008:
                return VoiceListenResult(
                    False,
                    "",
                    backend,
                    "No clear speech detected. Speak right after clicking Speak Command.",
                )

            if on_stage:
                on_stage("transcribing")
            if backend == "faster-whisper":
                transcript = self._transcribe_whisper(audio_f32)
            else:
                transcript = self._transcribe_vosk(audio_f32)

            if not transcript:
                return VoiceListenResult(
                    False,
                    "",
                    backend,
                    "Didn't catch any clear words. Try speaking closer or use Text Command.",
                )
            return VoiceListenResult(True, transcript, backend=backend)
        except Exception as exc:
            return VoiceListenResult(False, "", backend, f"Voice error ({backend}): {exc}")


class AlwaysOnWakeListener:
    """Siri-like hands-free listener using streaming Vosk wake word + faster-whisper command STT."""

    def __init__(
        self,
        voice_listener: OfflineVoiceListener,
        speaker: OfflineSpeaker,
        on_command: Callable[[str, str], None],
        on_status: Callable[[str], None],
    ) -> None:
        self.voice_listener = voice_listener
        self.speaker = speaker
        self.on_command = on_command
        self.on_status = on_status
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def is_supported(self) -> bool:
        return _find_vosk_dir(self.voice_listener.models_root) is not None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        if not self.is_supported() or self.is_running():
            return False
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()

    @staticmethod
    def _play_chime() -> None:
        try:
            import winsound

            threading.Thread(target=lambda: winsound.Beep(880, 90), daemon=True).start()
        except Exception:
            pass

    @staticmethod
    def _resample_i16(audio_i16: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
        if src_rate == dst_rate or len(audio_i16) == 0:
            return audio_i16
        target_len = int(len(audio_i16) * dst_rate / src_rate)
        x_old = np.linspace(0, 1, num=len(audio_i16), endpoint=False)
        x_new = np.linspace(0, 1, num=target_len, endpoint=False)
        return np.interp(x_new, x_old, audio_i16.astype(np.float32)).astype(np.int16)

    def _run_loop(self) -> None:
        from vosk import KaldiRecognizer

        try:
            vosk_model = self.voice_listener._ensure_vosk_model()
        except Exception as exc:
            self.on_status(f"Wake Error: {exc}")
            return

        grammar = json.dumps(["jarvis", "hey jarvis", "ok jarvis", "[unk]"])
        sample_rate = self.voice_listener.sample_rate
        device_rate = sample_rate
        try:
            sd.check_input_settings(samplerate=sample_rate, channels=1, dtype="int16")
        except Exception:
            dev_info = sd.query_devices(kind="input")
            device_rate = int(dev_info.get("default_samplerate", 44100))

        chunk_samples = int(device_rate * 0.1)
        ring_buffer: deque[np.ndarray] = deque(maxlen=18)  # 1.8s rolling audio for 1-breath commands
        wake_rec = KaldiRecognizer(vosk_model, sample_rate, grammar)

        self.on_status("listening")
        try:
            with sd.InputStream(
                samplerate=device_rate,
                channels=1,
                dtype="int16",
                blocksize=chunk_samples,
            ) as stream:
                while not self._stop_event.is_set():
                    data, _ = stream.read(chunk_samples)
                    # Suppress self-trigger while Jarvis is speaking + 0.6s echo tail
                    if self.speaker.is_speaking or (time.monotonic() - self.speaker.last_finished_at < 0.6):
                        ring_buffer.clear()
                        wake_rec = KaldiRecognizer(vosk_model, sample_rate, grammar)
                        continue

                    chunk_16k = self._resample_i16(data.flatten(), device_rate, sample_rate)
                    ring_buffer.append(chunk_16k)

                    detected = False
                    if wake_rec.AcceptWaveform(chunk_16k.tobytes()):
                        txt = json.loads(wake_rec.Result()).get("text", "")
                        detected = "jarvis" in txt
                    else:
                        partial = json.loads(wake_rec.PartialResult()).get("partial", "")
                        detected = "jarvis" in partial

                    if not detected:
                        continue

                    # Wake word heard! Capture remaining command audio until silence
                    self._play_chime()
                    self.on_status("triggered")
                    post_chunks: list[np.ndarray] = list(ring_buffer)[-12:]  # keep last 1.2s
                    heard_cmd_speech = False
                    silent_chunks = 0
                    ambient_samples: list[float] = []

                    for idx in range(65):  # up to 6.5s for command
                        if self._stop_event.is_set():
                            break
                        cdata, _ = stream.read(chunk_samples)
                        c16k = self._resample_i16(cdata.flatten(), device_rate, sample_rate)
                        post_chunks.append(c16k)
                        rms = float(np.sqrt(np.mean(c16k.astype(np.float32) ** 2)))
                        if idx < 2:
                            ambient_samples.append(rms)
                            continue
                        floor = float(np.mean(ambient_samples)) if ambient_samples else 80.0
                        thresh = max(90.0, min(floor * 1.8, 900.0))
                        if rms > thresh:
                            heard_cmd_speech = True
                            silent_chunks = 0
                        elif heard_cmd_speech:
                            silent_chunks += 1
                            if silent_chunks >= 12:
                                break
                        elif idx >= 28 and not heard_cmd_speech:
                            # Wait ~2.8s if user paused after saying "Jarvis"
                            break

                    self.on_status("transcribing")
                    combined_i16 = np.concatenate(post_chunks) if post_chunks else np.array([], dtype=np.int16)
                    audio_f32 = normalize_audio(combined_i16.astype(np.float32) / 32768.0)

                    backend = self.voice_listener.available_backend()
                    transcript = ""
                    if audio_f32.size > 0 and float(np.max(np.abs(audio_f32))) >= 0.008:
                        if backend == "faster-whisper":
                            transcript = self.voice_listener._transcribe_whisper(audio_f32)
                        elif backend == "vosk":
                            transcript = self.voice_listener._transcribe_vosk(audio_f32)

                    if transcript:
                        self.on_command(transcript, f"HandsFree:{backend}")

                    ring_buffer.clear()
                    wake_rec = KaldiRecognizer(vosk_model, sample_rate, grammar)
                    self.on_status("listening")
        except Exception as exc:
            self.on_status(f"Wake Error: {exc}")
