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
        try:
            return list(pool.map(fn, items))
        except BaseException:
            pool.shutdown(wait=False, cancel_futures=True)   # do not pay for requests not yet sent
            raise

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


class BudgetReached(LLMError):
    """The spending cap of the run is used up: no further call is made."""


# Spending of this process, over all LLM objects. A step that fails prints no
# summary, but its calls have been paid for: `caleidowiki run` reads the total
# here. With CALEIDOWIKI_SPEND_JOURNAL set, every paid call is also appended to
# that file at once, so the web page can account for a process that is killed.
_total_lock = threading.Lock()
_total_usd = 0.0


def spent_total() -> float:
    with _total_lock:
        return _total_usd


def _count_spend(usd: float) -> None:
    global _total_usd
    if usd <= 0:
        return
    with _total_lock:
        _total_usd += usd
        journal = os.environ.get("CALEIDOWIKI_SPEND_JOURNAL")
        if journal:
            with open(journal, "a", encoding="utf-8") as f:
                f.write(f"{usd:.6f}\n")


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
        self._room = threading.Condition(self._lock)   # signalled when a call ends
        self._inflight = 0
        self._max_call = 0.003      # dearest call so far, USD (a first guess until one has been paid)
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
            # Calls run in parallel: near the cap, wait for those in progress
            # instead of letting all of them overshoot it together.
            while (self.max_usd is not None and self._inflight
                   and self.cost_usd() + (self._inflight + 1) * self._max_call > self.max_usd):
                self._room.wait()
            if self.max_usd is not None and self.cost_usd() >= self.max_usd:
                raise BudgetReached(f"spending cap reached: {self.cost_usd():.4f} $ of {self.max_usd:.2f} $ "
                                    f"(responses received so far stay cached: re-run with a higher cap to continue)")
            self._inflight += 1
        try:
            call = self._openrouter if self.provider == "openrouter" else self._anthropic
            text, usage, usd, truncated = call(system, user, max_tokens)
            with self._lock:
                # The call has been paid for, whatever its answer is worth.
                before = self.cost_usd()
                for k, v in usage.items():
                    self.usage[k] += v
                self.billed_usd += usd
                self.calls += 1
                paid = self.cost_usd() - before
                self._max_call = max(self._max_call, paid)
                _count_spend(paid)
                if truncated:
                    raise LLMError(f"response truncated at {max_tokens} tokens")
                self.db.execute("INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?,?)",
                                (model_key, key, text, json.dumps(usage), time.time()))
                self.db.commit()
            return text
        finally:
            with self._lock:
                self._inflight -= 1
                self._room.notify_all()

    def _forget(self, text: str) -> None:
        """Drop an unusable answer from the cache, so that a later run asks again."""
        with self._lock:
            self.db.execute("DELETE FROM llm_cache WHERE response=?", (text,))
            self.db.commit()

    def _openrouter(self, system: str, user: str, max_tokens: int) -> tuple[str, dict, float, bool]:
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
            try:
                r = requests.post(OPENROUTER_URL, headers=headers, json=body, timeout=180)
            except (requests.ConnectionError, requests.Timeout) as ex:
                last = f"OpenRouter: no answer ({type(ex).__name__})"
                time.sleep(2 * (attempt + 1))
                continue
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
            return text, usage, float(u.get("cost") or 0.0), choice.get("finish_reason") == "length"
        raise LLMError(last or "OpenRouter: no response")

    def _anthropic(self, system: str, user: str, max_tokens: int) -> tuple[str, dict, float, bool]:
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
        return text, usage, 0.0, msg.stop_reason == "max_tokens"   # cost computed from the tokens (cost_usd)

    def complete_json(self, system: str, user: str, max_tokens: int = 8000):
        text = self.complete(system, user, max_tokens)
        try:
            return parse_json(text)
        except ValueError:
            # A second attempt with the instruction repeated. If it works, both
            # answers stay cached (a re-run follows the same path for free); if
            # it does not, neither is kept, or the same request would fail for ever.
            second = self.complete(system, user + "\n\nReply with JSON only, no prose, no code fences.", max_tokens)
            try:
                return parse_json(second)
            except ValueError as ex:
                self._forget(text)
                self._forget(second)
                raise LLMError(str(ex)) from ex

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
