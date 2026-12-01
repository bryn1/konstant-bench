"""Lane E OpenAI-compatible client via litellm (REUSE: mini-swe-agent's client layer).

Decoding is pinned here and ONLY here, so both arms provably share it: same model id, same
temperature, same max_tokens. The lane SAMPLES (temp 0.6, not greedy) — single runs are
directional, never reproducible A/B numbers.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

BASE_URL = "http://192.168.5.223:8888/v1"
MODEL_ID = "qwen3.8-flash-next"  # exact endpoint id (validated; unknown names 404)
DECODING = {"temperature": 0.6}  # sampling, NOT greedy — see fleet facts, MC 12710
RETRIES = 3


class LaneE:
    """One client per (model, decoding) pin. call() returns a normalized transcript entry."""

    def __init__(self, model: str = MODEL_ID, base_url: str = BASE_URL,
                 max_tokens: int = 900, **decoding: Any) -> None:
        self.model = model
        self.base_url = base_url
        self.max_tokens = max_tokens
        self.decoding = dict(DECODING, **decoding)
        self.last_kwargs: Optional[Dict[str, Any]] = None  # last request kwargs (test hook)

    def call(self, messages: List[Dict[str, Any]],
             tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """One model turn. Returns {content, tool_calls, prompt_tokens, completion_tokens, wall_clock_s}."""
        import litellm  # lazy: keeps unit-test import fast and offline

        kwargs: Dict[str, Any] = dict(
            model=f"openai/{self.model}", api_base=self.base_url, api_key="EMPTY",
            messages=messages, max_tokens=self.max_tokens, **self.decoding)
        if tools:
            kwargs["tools"] = tools
        self.last_kwargs = dict(kwargs)
        err: Optional[Exception] = None
        for _ in range(RETRIES):  # lane can queue; a generous retry beats a flaked cell
            try:
                t0 = time.time()
                resp = litellm.completion(**kwargs)
                wall = time.time() - t0
                break
            except Exception as e:  # noqa: BLE001 — retry any transport error
                err = e
                time.sleep(2.0)
        else:
            raise RuntimeError(f"Lane E call failed after {RETRIES} tries: {err}")
        msg = resp.choices[0].message
        usage = dict(resp.usage or {})
        tool_calls = []
        for tc in (getattr(msg, "tool_calls", None) or []):
            tool_calls.append({"id": tc.id, "name": tc.function.name,
                               "arguments": tc.function.arguments})
        return {"content": msg.content, "tool_calls": tool_calls,
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
                "finish_reason": resp.choices[0].finish_reason,
                "wall_clock_s": round(wall, 3)}
