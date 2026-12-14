"""Hybrid local NLP Intent Classifier (TF-IDF + Logistic Regression + Cosine OOD Gate)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity

FILLER_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "me",
        "my",
        "i",
        "is",
        "it",
        "to",
        "for",
        "of",
        "in",
        "on",
        "at",
        "by",
        "can",
        "you",
        "please",
        "this",
        "that",
        "and",
        "or",
    }
)


@dataclass(frozen=True)
class IntentCandidate:
    """Single predicted intent candidate with probability and similarity breakdown."""

    tag: str
    label: str
    confidence: float
    lr_probability: float
    cosine_similarity: float


@dataclass(frozen=True)
class PredictionResult:
    """Full NLP classification output for a user command."""

    raw_text: str
    cleaned_text: str
    intent_tag: str
    intent_label: str
    confidence: float
    lr_probability: float
    cosine_similarity: float
    decision: str  # "EXECUTE", "CONFIRM", or "UNKNOWN"
    top_candidates: List[IntentCandidate]


class IntentClassifier:
    """TF-IDF + Logistic Regression classifier with content-token OOD calibration."""

    def __init__(
        self,
        intents_path: Path,
        high_threshold: float = 0.65,
        low_threshold: float = 0.40,
    ) -> None:
        self.intents_path = Path(intents_path)
        self.high_threshold = high_threshold
        self.low_threshold = low_threshold
        self.labels: dict[str, str] = {}
        self.patterns: List[str] = []
        self.tags: List[str] = []
        self.vectorizer = TfidfVectorizer(
            ngram_range=(1, 2),
            lowercase=True,
            sublinear_tf=True,
        )
        self.classifier = LogisticRegression(
            C=25.0,
            max_iter=1000,
            random_state=42,
        )
        self.pattern_matrix = None
        self.vocab_size = 0
        self._load_and_train()

    def _load_and_train(self) -> None:
        data = json.loads(self.intents_path.read_text(encoding="utf-8"))
        for entry in data.get("intents", []):
            tag = entry["tag"]
            self.labels[tag] = entry.get("label", tag.replace("_", " "))
            for pattern in entry.get("patterns", []):
                cleaned = pattern.strip().lower()
                if cleaned:
                    self.patterns.append(cleaned)
                    self.tags.append(tag)

        if not self.patterns:
            raise ValueError(f"No training patterns found in {self.intents_path}")

        self.pattern_matrix = self.vectorizer.fit_transform(self.patterns)
        self.vocab_size = len(self.vectorizer.vocabulary_)
        self.classifier.fit(self.pattern_matrix, self.tags)

    def _content_coverage(self, cleaned_text: str) -> Tuple[float, int]:
        """Return (coverage ratio, matched meaningful content word count) excluding filler pronouns."""
        tokens = [t for t in cleaned_text.split() if len(t) > 1]
        if not tokens:
            return 0.0, 0
        content_tokens = [t for t in tokens if t not in FILLER_STOPWORDS]
        probe_tokens = content_tokens if content_tokens else tokens
        matched = sum(1 for t in probe_tokens if t in self.vectorizer.vocabulary_)
        return matched / len(probe_tokens), matched if content_tokens else 0

    def _score_candidate(
        self, query_vec, tag: str, lr_prob: float, coverage: float, content_hits: int
    ) -> Tuple[float, float]:
        tag_indices = [idx for idx, t in enumerate(self.tags) if t == tag]
        sims = cosine_similarity(query_vec, self.pattern_matrix[tag_indices])[0]
        max_sim = float(np.max(sims)) if len(sims) else 0.0

        # Out-of-distribution guard: if zero meaningful content words matched, or
        # overall query coverage + similarity are both weak, stay below 0.40.
        if content_hits == 0 or max_sim < 0.12 or (coverage < 0.35 and max_sim < 0.50):
            combined = max_sim * 0.40 + lr_prob * 0.15
        else:
            combined = 0.55 * max_sim + 0.45 * lr_prob
            if max_sim >= 0.70 and lr_prob >= 0.40:
                combined = max(combined, 0.50 * max_sim + 0.50 * min(1.0, lr_prob * 1.45))

        return float(np.clip(combined, 0.0, 1.0)), max_sim

    def predict(self, text: str) -> PredictionResult:
        """Classify a command string and return confidence, decision tier, and top 3 candidates."""
        cleaned = " ".join(text.strip().lower().split())
        if not cleaned:
            return PredictionResult(
                raw_text=text,
                cleaned_text="",
                intent_tag="unknown",
                intent_label="unknown command",
                confidence=0.0,
                lr_probability=0.0,
                cosine_similarity=0.0,
                decision="UNKNOWN",
                top_candidates=[],
            )

        query_vec = self.vectorizer.transform([cleaned])
        probs = self.classifier.predict_proba(query_vec)[0]
        classes = [str(c) for c in self.classifier.classes_]
        coverage, content_hits = self._content_coverage(cleaned)

        candidates: List[IntentCandidate] = []
        for tag, lr_prob in zip(classes, probs):
            combined, max_sim = self._score_candidate(
                query_vec, tag, float(lr_prob), coverage, content_hits
            )
            candidates.append(
                IntentCandidate(
                    tag=tag,
                    label=self.labels.get(tag, tag),
                    confidence=combined,
                    lr_probability=float(lr_prob),
                    cosine_similarity=max_sim,
                )
            )

        candidates.sort(key=lambda c: c.confidence, reverse=True)
        best = candidates[0]

        if best.confidence >= self.high_threshold:
            decision = "EXECUTE"
        elif best.confidence >= self.low_threshold:
            decision = "CONFIRM"
        else:
            decision = "UNKNOWN"

        return PredictionResult(
            raw_text=text,
            cleaned_text=cleaned,
            intent_tag=best.tag if decision != "UNKNOWN" else "unknown",
            intent_label=best.label if decision != "UNKNOWN" else "unknown command",
            confidence=best.confidence,
            lr_probability=best.lr_probability,
            cosine_similarity=best.cosine_similarity,
            decision=decision,
            top_candidates=candidates[:3],
        )

    def get_model_summary(self) -> dict[str, int | str]:
        return {
            "vectorizer": "TfidfVectorizer (1-2 grams)",
            "classifier": "LogisticRegression + Cosine OOD Gate",
            "num_intents": len(self.labels),
            "num_patterns": len(self.patterns),
            "vocab_size": self.vocab_size,
        }
