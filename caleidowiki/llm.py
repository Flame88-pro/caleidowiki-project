"""Model calls with a per-request cache and token accounting.

API keys live only in environment variables (ANTHROPIC_API_KEY or
OPENROUTER_API_KEY), never in a file. Every request (model + system prompt +
message) is stored in an SQLite cache: re-running a command on the same
revision costs nothing and is reproducible. The system prompt is marked for
the provider's prompt cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def parallel(fn, items: list, workers: int = 6) -> list:
    """Apply fn to every item in parallel; results come back in item order.
    The first error aborts the run; responses already received stay cached."""
    if workers <= 1 or len(items) <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, items))

DEFAULT_MODEL = "claude-haiku-5-5"

# USD per million tokens (see docs/DESIGN.md, "Models and costs").
# With OpenRouter the actual cost comes back in the response and this table is unused.
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01),      # input, output, cache read
    "claude-sonnet-5-5": (3.0, 15.0, 0.30),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
}

# Anthropic model names -> OpenRouter ids (https://openrouter.ai/models).
OPENROUTER_IDS = {
    "claude-haiku-5-5": "anthropic/claude-haiku-5.5",
    "claude-sonnet-5-5": "anthropic/claude-sonnet-5.5",
    "claude-opus-5-5": "anthropic/claude-opus-5.5",
}
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def default_provider() -> str:
    """OpenRouter if its key is set, otherwise the Anthropic API directly."""
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    return "anthropic"

SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_cache (
    model TEXT NOT NULL,
    key TEXT NOT NULL,
    response TEXT NOT NULL,
    usage TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (model, key)
);
"""


class LLMError(RuntimeError):
    pass


class LLM:
    def __init__(self, cache_path: Path | str, model: str = DEFAULT_MODEL, provider: str | None = None,
                 reasoning: str | None = None):
        self.provider = provider or default_provider()
        self.reasoning = reasoning   # OpenRouter: "low" | "medium" | "high" (model reasoning effort)
        if self.provider == "openrouter":
            self.model = OPENROUTER_IDS.get(model, model)
        else:
            self.model = model
        # Calls may come from several threads (see parallel): one shared
        # connection, guarded by a lock together with the counters.
        self.db = sqlite3.connect(str(cache_path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self._lock = threading.Lock()
        self._client = None
        self.calls = 0
        self.cached = 0
        self.usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self.billed_usd = 0.0   # cost reported by the provider (OpenRouter)
        self.max_usd: float | None = None   # spending cap for this run (None = no cap)

    def _get_client(self):
        if self._client is None:
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise LLMError("ANTHROPIC_API_KEY is not set: set it in the environment (never in a file) and retry.")
            from anthropic import Anthropic
            self._client = Anthropic()
        return self._client

    def complete(self, system: str, user: str, max_tokens: int = 8000) -> str:
        # The cache is provider-independent: same model and same prompt give
        # the same response, whichever route it came through.
        model_key = next((k for k, v in OPENROUTER_IDS.items() if v == self.model), self.model)
        tag = f"\n\x00\n{self.reasoning}" if self.reasoning else ""
        key = hashlib.sha256(f"{system}\n\x00\n{user}\n\x00\n{max_tokens}{tag}".encode("utf-8")).hexdigest()
        with self._lock:
            row = self.db.execute("SELECT response FROM llm_cache WHERE model=? AND key=?", (model_key, key)).fetchone()
            if row:
                self.cached += 1
                return row[0]
            if self.max_usd is not None and self.cost_usd() >= self.max_usd:
                raise LLMError(f"spending cap reached: {self.cost_usd():.4f} $ of {self.max_usd:.2f} $ "
                               f"(responses received so far stay cached: re-run with a higher cap to continue)")
        if self.provider == "openrouter":
            text, usage = self._openrouter(system, user, max_tokens)
        else:
            text, usage = self._anthropic(system, user, max_tokens)
        with self._lock:
            for k, v in usage.items():
                self.usage[k] += v
            self.calls += 1
            self.db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?)",
                            (model_key, key, text, json.dumps(usage), time.time()))
            self.db.commit()
        return text

    def _openrouter(self, system: str, user: str, max_tokens: int) -> tuple[str, dict]:
        import requests
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise LLMError("OPENROUTER_API_KEY is not set: set it in the environment (never in a file) and retry.")
        body = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": max_tokens,
            "usage": {"include": True},
            **({"reasoning": {"effort": self.reasoning}} if self.reasoning else {}),
            # Non-Anthropic models follow JSON more reliably when it is requested as the response format.
            **({} if self.model.startswith("anthropic/") else {"response_format": {"type": "json_object"}}),
            "messages": [
                # cache_control is forwarded to Anthropic: the system prompt stays in the provider cache.
                {"role": "system", "content": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]},
                {"role": "user", "content": user},
            ],
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
                   "HTTP-Referer": "https://github.com/Flame88-pro/caleidowiki-project", "X-Title": "CaleidoWiki"}
        last = None
        for attempt in range(3):
            r = requests.post(OPENROUTER_URL, headers=headers, json=body, timeout=180)
            if r.status_code in (401, 403):
                raise LLMError(f"OpenRouter {r.status_code}: key rejected ({r.text[:200]})")
            if r.status_code in (408, 429, 500, 502, 503, 524):
                last = f"OpenRouter {r.status_code}: {r.text[:200]}"
                time.sleep(2 * (attempt + 1))
                continue
            if not r.ok:
                raise LLMError(f"OpenRouter {r.status_code}: {r.text[:300]}")
            j = r.json()
            if j.get("error"):
                raise LLMError(f"OpenRouter: {j['error']}")
            choice = (j.get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content") or ""
            if isinstance(text, list):
                text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
            u = j.get("usage") or {}
            det = u.get("prompt_tokens_details") or {}
            cached = int(det.get("cached_tokens") or 0)
            usage = {"input": int(u.get("prompt_tokens") or 0) - cached, "output": int(u.get("completion_tokens") or 0),
                     "cache_read": cached, "cache_write": 0}
            self.billed_usd += float(u.get("cost") or 0.0)
            if choice.get("finish_reason") == "length":
                raise LLMError(f"response truncated at {max_tokens} tokens")
            return text, usage
        raise LLMError(last or "OpenRouter: no response")

    def _anthropic(self, system: str, user: str, max_tokens: int) -> tuple[str, dict]:
        client = self._get_client()
        msg = client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        u = msg.usage
        usage = {
            "input": getattr(u, "input_tokens", 0) or 0,
            "output": getattr(u, "output_tokens", 0) or 0,
            "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0,
        }
        if msg.stop_reason == "max_tokens":
            raise LLMError(f"response truncated at {max_tokens} tokens")
        return text, usage

    def complete_json(self, system: str, user: str, max_tokens: int = 8000):
        text = self.complete(system, user, max_tokens)
        try:
            return parse_json(text)
        except ValueError:
            # A second attempt with the instruction repeated; the first response
            # stays cached under its own key, this one under a different key.
            text = self.complete(system, user + "\n\nReply with JSON only, no prose, no code fences.", max_tokens)
            return parse_json(text)

    def cost_usd(self) -> float:
        if self.provider == "openrouter":
            return self.billed_usd
        p_in, p_out, p_cache = PRICES.get(self.model, (0.0, 0.0, 0.0))
        u = self.usage
        return (u["input"] * p_in + u["cache_write"] * p_in * 1.25 + u["cache_read"] * p_cache + u["output"] * p_out) / 1e6

    def summary(self) -> str:
        u = self.usage
        how = "charged" if self.provider == "openrouter" else "estimated"
        return (f"{self.model} via {self.provider}: {self.calls} calls ({self.cached} cached), "
                f"{u['input'] + u['cache_read'] + u['cache_write']} tokens in, {u['output']} out, "
                f"{self.cost_usd():.4f} $ {how}")


def parse_json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    m = re.search(r"[\[{]", t)
    if m:
        for end in range(len(t), m.start(), -1):
            if t[end - 1] in "]}":
                try:
                    return json.loads(t[m.start():end])
                except json.JSONDecodeError:
                    continue
    raise ValueError(f"response is not JSON: {t[:200]!r}")
