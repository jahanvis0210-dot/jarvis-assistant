"""Core Jarvis Assistant orchestrator combining Hybrid NLP, SQLite, Skills, and Local Ollama."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from jarvis.config import AppConfig
from jarvis.llm_fallback import LocalLLMClient
from jarvis.nlp_engine import IntentClassifier, PredictionResult
from jarvis.skills import ActionResult, SkillRegistry
from jarvis.skills.media_utils import MediaAndUtilitySkills
from jarvis.skills.os_control import OSControlSkills
from jarvis.skills.productivity import ProductivitySkills
from jarvis.storage import JarvisStorage

CONFIRM_YES = frozenset({"yes", "y", "yeah", "yep", "sure", "confirm", "do it", "execute", "ok", "okay"})
CONFIRM_NO = frozenset({"no", "n", "nope", "cancel", "stop", "never mind", "nevermind"})
WAKE_PREFIX_RE = re.compile(
    r"^(?:.*?\bjarvis\b|(?:here'?s\s+(?:our\s+list|service|this)|page\s+address|hey\s+charvis)\s*,)\s*[,.:;-]*",
    re.IGNORECASE,
)


def strip_wake_word(text: str) -> str:
    """Remove leading 'Jarvis' (or common Whisper mishearings before a command)."""
    return WAKE_PREFIX_RE.sub("", text.strip(), count=1).strip()


@dataclass(frozen=True)
class PendingCommand:
    raw_text: str
    intent_tag: str
    intent_label: str
    confidence: float
    prediction: PredictionResult


@dataclass(frozen=True)
class TurnResult:
    source: str
    command_text: str
    prediction: PredictionResult
    action_result: ActionResult
    status: str  # "EXECUTED", "PENDING_CONFIRMATION", "CONFIRMED", "CANCELLED", "LLM_ANSWERED", "UNKNOWN"
    requires_confirmation: bool = False


class JarvisAssistant:
    """Routes commands through NLP confidence thresholds, skills, SQLite, and local Ollama."""

    def __init__(self, config: AppConfig, dry_run: bool = False) -> None:
        self.config = config
        self.storage = JarvisStorage(config.db_path)
        self.classifier = IntentClassifier(
            config.intents_path,
            high_threshold=config.high_confidence_threshold,
            low_threshold=config.low_confidence_threshold,
        )
        self.llm = LocalLLMClient(
            base_url=config.ollama_base_url,
            preferred_models=config.preferred_ollama_models,
            dry_run=dry_run,
        )
        self.registry = SkillRegistry()
        self.registry.register_many(OSControlSkills(config, dry_run=dry_run).handlers())
        self.registry.register_many(ProductivitySkills(self.storage).handlers())
        self.registry.register_many(MediaAndUtilitySkills(self.storage, dry_run=dry_run).handlers())
        self.registry.register("ask_llm", self._handle_llm_intent)
        self.pending: Optional[PendingCommand] = None

    def _handle_llm_intent(self, command_text: str) -> ActionResult:
        ok, model_used, reply = self.llm.ask(command_text)
        return ActionResult(
            action_name=f"Local Ollama ({model_used})" if ok else "Local Ollama Unavailable",
            response_text=reply,
            executed=ok,
        )

    def _finish_turn(
        self,
        source: str,
        command_text: str,
        prediction: PredictionResult,
        action_result: ActionResult,
        status: str,
        requires_confirmation: bool = False,
    ) -> TurnResult:
        self.storage.log_command(
            source=source,
            command_text=command_text,
            intent_tag=prediction.intent_tag,
            confidence=prediction.confidence,
            status=status,
            action_name=action_result.action_name,
            response_text=action_result.response_text,
        )
        return TurnResult(
            source=source,
            command_text=command_text,
            prediction=prediction,
            action_result=action_result,
            status=status,
            requires_confirmation=requires_confirmation,
        )

    def process_command(self, text: str, source: str = "Text") -> TurnResult:
        normalized = strip_wake_word(text) or text.strip()
        cleaned = " ".join(normalized.lower().split())

        if self.pending is not None:
            if cleaned in CONFIRM_YES:
                return self.confirm_pending(source=source)
            if cleaned in CONFIRM_NO:
                return self.cancel_pending(source=source)

        prediction = self.classifier.predict(normalized)

        # Universal "open <anything>" / "launch <anything>" / "play ... on youtube/spotify" fast-path
        if prediction.decision != "EXECUTE" and (
            re.match(r"^(?:open|launch|start)\s+[a-z0-9]", cleaned)
            or (("youtube" in cleaned or "spotify" in cleaned) and re.match(r"^(?:play|listen)\s+", cleaned))
        ):
            res = self.registry.execute("open_app", normalized)
            if res.executed:
                self.pending = None
                return self._finish_turn(source, normalized, prediction, res, "EXECUTED")

        if prediction.decision == "EXECUTE":
            self.pending = None
            res = self.registry.execute(prediction.intent_tag, normalized)
            status = "LLM_ANSWERED" if prediction.intent_tag == "ask_llm" and res.executed else "EXECUTED"
            return self._finish_turn(source, normalized, prediction, res, status)

        # Open-ended informational questions ("what is democracy") answer directly via Ollama or Google+Wiki
        if self.llm.looks_like_general_question(normalized):
            self.pending = None
            ok, model_used, reply = self.llm.ask(normalized)
            if ok:
                if model_used in {"google+wiki", "google+web"}:
                    action_label = "Chrome Google + Web Solution"
                elif model_used == "math":
                    action_label = "Chrome Google + Math Solution"
                elif model_used == "chrome-google":
                    action_label = "Chrome Google Search"
                else:
                    action_label = f"Chrome + Ollama ({model_used})"
                res = ActionResult(action_label, reply, executed=True)
                return self._finish_turn(source, normalized, prediction, res, "LLM_ANSWERED")

        if prediction.decision == "CONFIRM":
            self.pending = PendingCommand(
                raw_text=normalized,
                intent_tag=prediction.intent_tag,
                intent_label=prediction.intent_label,
                confidence=prediction.confidence,
                prediction=prediction,
            )
            res = ActionResult(
                action_name=f"Awaiting Confirmation ({prediction.intent_tag})",
                response_text=(
                    f"I am {prediction.confidence * 100:.0f}% sure. "
                    f"Did you mean '{prediction.intent_label}'? Click Confirm or say Yes."
                ),
                executed=False,
            )
            return self._finish_turn(source, normalized, prediction, res, "PENDING_CONFIRMATION", True)

        # Low confidence (< 40%)
        self.pending = None
        top = prediction.top_candidates[0] if prediction.top_candidates else None
        best_guess = top.tag if top else "none"
        self.storage.log_unknown(source, normalized.strip(), best_guess, prediction.confidence)
        res = ActionResult(
            action_name="Logged Unknown Command (SQLite)",
            response_text=(
                f"Sorry, I didn't understand '{normalized.strip()}' "
                f"(confidence {prediction.confidence * 100:.0f}%). I've logged it to SQLite."
            ),
            executed=False,
        )
        return self._finish_turn(source, normalized, prediction, res, "UNKNOWN")

    def confirm_pending(self, source: str = "UI") -> TurnResult:
        if self.pending is None:
            empty = self.classifier.predict("")
            return TurnResult(source, "", empty, ActionResult("No Pending Action", "Nothing to confirm.", False), "CANCELLED")
        pending = self.pending
        self.pending = None
        res = self.registry.execute(pending.intent_tag, pending.raw_text)
        return self._finish_turn(source, pending.raw_text, pending.prediction, res, "CONFIRMED")

    def cancel_pending(self, source: str = "UI") -> TurnResult:
        if self.pending is None:
            empty = self.classifier.predict("")
            return TurnResult(source, "", empty, ActionResult("Cancelled", "Nothing to cancel.", False), "CANCELLED")
        pending = self.pending
        self.pending = None
        res = ActionResult("Cancelled by User", "Okay, I cancelled that action.", executed=False)
        return self._finish_turn(source, pending.raw_text, pending.prediction, res, "CANCELLED")
