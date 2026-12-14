"""Question answering engine: Math AST, Online Web Search (Wikipedia + DDG + Chrome), and optional Ollama."""

from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote, quote_plus

import requests

from jarvis.skills import open_url_in_chrome

QUESTION_STARTERS = (
    "what ",
    "what's ",
    "who ",
    "who's ",
    "whom ",
    "whose ",
    "when ",
    "where ",
    "why ",
    "how ",
    "which ",
    "is ",
    "are ",
    "was ",
    "were ",
    "do ",
    "does ",
    "did ",
    "can ",
    "could ",
    "would ",
    "should ",
    "explain ",
    "define ",
    "summarize ",
    "compare ",
    "difference ",
    "tell me ",
    "meaning ",
    "calculate ",
    "solve ",
    "write ",
    "give me ",
)

_BINARY_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


@dataclass(frozen=True)
class LLMStatus:
    """Connection status for Q&A backend."""

    available: bool
    model_name: str
    detail: str


def _extract_topic(question: str) -> str:
    cleaned = " ".join(question.strip().rstrip("?.!").split())
    pattern = (
        r"^(?:can you tell me|tell me about|what do you mean by|what does|meaning of|"
        r"what is|what are|who is|who was|who invented|define|explain|summarize)\s+"
        r"(?:a|an|the\s+)?(.+?)(?:\s+mean)?$"
    )
    m = re.match(pattern, cleaned, flags=re.IGNORECASE)
    return m.group(1).strip() if m else cleaned


def _first_two_sentences(text: str) -> str:
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(sentences[:2]).strip()


def _safe_eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        return _BINARY_OPS[type(node.op)](_safe_eval_ast(node.left), _safe_eval_ast(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_safe_eval_ast(node.operand))
    raise ValueError("Unsupported math expression")


def try_eval_math(prompt: str) -> Optional[str]:
    """Safely evaluate spoken/typed math queries (e.g., 'what is 25 times 48')."""
    lowered = prompt.lower().strip().rstrip("?.!")
    pct = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+(\d+(?:\.\d+)?)", lowered)
    if pct:
        val = (float(pct.group(1)) / 100.0) * float(pct.group(2))
        return f"{val:g}"

    expr = re.sub(r"^(?:what is|calculate|solve|evaluate)\s+", "", lowered)
    replacements = (
        (r"\bplus\b", "+"),
        (r"\bminus\b", "-"),
        (r"\b(?:times|multiplied by|into)\b", "*"),
        (r"\b(?:divided by|over)\b", "/"),
        (r"\bto the power of\b|\bpower\b", "**"),
    )
    for pat, sym in replacements:
        expr = re.sub(pat, sym, expr)
    expr = expr.replace("x", "*") if re.search(r"\d\s*x\s*\d", expr) else expr

    if not re.fullmatch(r"[\d\s+\-*/().%]+", expr) or not re.search(r"[+\-*/%]", expr):
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        result = _safe_eval_ast(tree)
        return str(int(result)) if result.is_integer() else f"{result:.4f}".rstrip("0").rstrip(".")
    except Exception:
        return None


class LocalLLMClient:
    """Answers every question: Math AST, Online Wikipedia + DuckDuckGo Web Search + Chrome, or Ollama."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        preferred_models: tuple[str, ...] = (
            "llama3.2:1b",
            "qwen2.5:1.5b",
            "gemma2:2b",
            "phi3:mini",
            "llama3.2:3b",
        ),
        dry_run: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.preferred_models = preferred_models
        self.dry_run = dry_run
        self._cached_model: Optional[str] = None

    @staticmethod
    def looks_like_general_question(text: str) -> bool:
        """Detect questions, definitions, how-tos, calculations, and general requests."""
        lowered = " ".join(text.strip().lower().split())
        if not lowered:
            return False
        if lowered.endswith("?") or any(lowered.startswith(q) for q in QUESTION_STARTERS):
            return True
        return try_eval_math(lowered) is not None

    def check_status(self) -> LLMStatus:
        """Probe local Ollama daemon; falls back cleanly to Online Chrome+Web mode."""
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=1.5)
            resp.raise_for_status()
            models = [m.get("name", "") for m in resp.json().get("models", []) if m.get("name")]
        except Exception:
            self._cached_model = None
            return LLMStatus(
                available=False,
                model_name="",
                detail="Online Q&A: Chrome + Web Ready",
            )

        if not models:
            self._cached_model = None
            return LLMStatus(
                available=False,
                model_name="",
                detail="Online Q&A: Chrome + Web Ready",
            )

        chosen = models[0]
        for pref in self.preferred_models:
            match = next((m for m in models if m == pref or m.startswith(pref.split(":")[0])), None)
            if match:
                chosen = match
                break

        self._cached_model = chosen
        return LLMStatus(available=True, model_name=chosen, detail=f"Ollama + Online ({chosen})")

    def _fetch_wiki_summary(self, title: str) -> Optional[str]:
        headers = {"User-Agent": "JarvisDesktopAssistant/1.0"}
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}"
        r = requests.get(url, headers=headers, timeout=3.0)
        if r.status_code == 200:
            data = r.json()
            if data.get("type") == "disambiguation":
                return None
            extract = (data.get("extract") or "").strip()
            if extract:
                return _first_two_sentences(extract)
        return None

    def _fetch_ddgs_snippet(self, prompt: str) -> Optional[str]:
        """Query live web search snippets via ddgs so coding/how-to/current questions get answered."""
        try:
            from ddgs import DDGS

            results = DDGS().text(prompt.strip(), max_results=3)
            for item in results or []:
                body = " ".join(str(item.get("body", "")).split())
                if len(body) >= 35:
                    return _first_two_sentences(body)
        except Exception:
            pass
        return None

    def _web_summary_answer(self, prompt: str) -> tuple[bool, Optional[str]]:
        """Open Google search in Chrome and fetch a concise direct solution from online sources."""
        topic = _extract_topic(prompt)
        summary: Optional[str] = None
        headers = {"User-Agent": "JarvisDesktopAssistant/1.0"}
        lowered = prompt.lower().strip()
        is_definition_like = lowered.startswith(
            ("what is ", "what are ", "what do you mean", "who is ", "who was ", "define ", "explain ", "meaning of ")
        )

        # 1. For definitions/concepts, try Wikipedia first for crisp textbook accuracy
        if is_definition_like:
            try:
                summary = self._fetch_wiki_summary(topic)
            except Exception:
                pass
            if not summary:
                try:
                    sr_resp = requests.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "list": "search",
                            "srsearch": topic,
                            "format": "json",
                            "srlimit": 1,
                        },
                        headers=headers,
                        timeout=3.0,
                    )
                    if sr_resp.status_code == 200:
                        hits = sr_resp.json().get("query", {}).get("search", [])
                        if hits:
                            summary = self._fetch_wiki_summary(hits[0]["title"])
                except Exception:
                    pass

        # 2. DuckDuckGo Instant Answer API
        if not summary:
            try:
                ddg = requests.get(
                    "https://api.duckduckgo.com/",
                    params={"q": topic, "format": "json", "no_html": "1", "skip_disambig": "1"},
                    timeout=3.0,
                )
                if ddg.status_code == 200:
                    abstract = (ddg.json().get("AbstractText") or "").strip()
                    if abstract:
                        summary = _first_two_sentences(abstract)
            except Exception:
                pass

        # 3. Live web search snippets (answers how-to, coding, recent, and open-ended questions)
        if not summary:
            summary = self._fetch_ddgs_snippet(prompt)

        # Always open Google in Chrome for the user's question
        google_url = f"https://www.google.com/search?q={quote_plus(prompt.strip())}"
        if not self.dry_run:
            open_url_in_chrome(google_url)

        return (summary is not None), summary

    def ask(self, prompt: str) -> tuple[bool, str, str]:
        """Answer every question directly (solution only) and open Google in Chrome."""
        math_ans = try_eval_math(prompt)
        if math_ans is not None:
            if not self.dry_run:
                open_url_in_chrome(f"https://www.google.com/search?q={quote_plus(prompt.strip())}")
            return True, "math", math_ans

        status = self.check_status()
        if status.available:
            payload = {
                "model": status.model_name,
                "stream": False,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Provide only the direct, concise solution in 1 to 3 clear sentences. "
                            "Do not include filler introductions."
                        ),
                    },
                    {"role": "user", "content": prompt.strip()},
                ],
                "options": {"temperature": 0.2, "num_predict": 140},
            }
            try:
                resp = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=30.0)
                resp.raise_for_status()
                reply = resp.json().get("message", {}).get("content", "").strip()
                if reply:
                    if not self.dry_run:
                        open_url_in_chrome(f"https://www.google.com/search?q={quote_plus(prompt.strip())}")
                    return True, status.model_name, reply
            except Exception:
                pass

        found, web_reply = self._web_summary_answer(prompt)
        if found and web_reply:
            return True, "google+web", web_reply

        return (
            True,
            "chrome-google",
            f"Opened Google in Chrome for '{_extract_topic(prompt)}'.",
        )
