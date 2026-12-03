"""Model adapters. The real ones need an API key; 'mock' and 'mock-noisy' run offline for testing the pipeline."""
from __future__ import annotations

import json
import os
import random
import re
import time

from .data import norm

STOPWORDS = set("a an the and or but of to in on at for with from by is are was were be been it its he she they them his her their i me my you your we our this that these those as so if then than also just very really".split())


class LLM:
    def complete(self, system: str, user: str, context: dict) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class AnthropicLLM(LLM):
    def __init__(self, model: str, temperature: float, max_tokens: int):
        import anthropic  # imported lazily so offline tests need no package
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens

    def complete(self, system, user, context):
        msg = self.client.messages.create(
            model=self.model, max_tokens=self.max_tokens, temperature=self.temperature,
            system=system, messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


class OpenAILLM(LLM):
    def __init__(self, model: str, temperature: float, max_tokens: int):
        from openai import OpenAI
        self.client = OpenAI()  # reads OPENAI_API_KEY
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens

    def complete(self, system, user, context):
        r = self.client.chat.completions.create(
            model=self.model, temperature=self.temperature, max_tokens=self.max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return r.choices[0].message.content


class GeminiLLM(LLM):
    """Google's free-tier-eligible provider. Reads GEMINI_API_KEY (get one free, no card needed,
    at aistudio.google.com/apikey). Uses response_mime_type="application/json" so Gemini itself
    enforces valid JSON output, on top of the pipeline's own parse_json/validate checks.

    The free tier has a real, low requests-per-minute limit (varies by model and account; check
    your own limit in the AI Studio console). This retries with exponential backoff on 429s
    instead of failing the whole run over one rate-limit hit.
    """

    def __init__(self, model: str, temperature: float, max_tokens: int):
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "Set GEMINI_API_KEY first. Get a free key (no card needed) at "
                "https://aistudio.google.com/apikey"
            )
        from google import genai  # imported lazily so offline tests need no package
        self.genai = genai
        # 180s: "thinking" models can take a while on longer detection prompts (full snippet
        # list + response text); the SDK's default timeout is too short for that.
        self.client = genai.Client(
            api_key=api_key,
            http_options=genai.types.HttpOptions(timeout=180_000),
        )
        self.model, self.temperature, self.max_tokens = model, temperature, max_tokens

    # Errors that retrying will never fix: a wrong model name, a bad/revoked key, or a request
    # genuinely rejected as invalid. Everything else (rate limits, server overload, timeouts,
    # a dropped network connection, anything we haven't seen yet) is treated as transient and
    # retried, since on a free-tier key over a home network, the odds are it's temporary.
    PERMANENT = ("NOT_FOUND", "404", "PERMISSION_DENIED", "403", "UNAUTHENTICATED", "401",
                 "INVALID_ARGUMENT", "API key not valid", "API_KEY_INVALID")

    def complete(self, system, user, context):
        config = self.genai.types.GenerateContentConfig(
            system_instruction=system,
            temperature=self.temperature,
            max_output_tokens=self.max_tokens,
            response_mime_type="application/json",
        )
        delay = 2.0
        last_err = None
        for attempt in range(8):
            try:
                resp = self.client.models.generate_content(
                    model=self.model, contents=user, config=config,
                )
                return resp.text
            except Exception as e:
                if any(p in str(e) for p in self.PERMANENT):
                    raise  # retrying a bad model name or key just wastes time, fail fast instead
                last_err = e
                if attempt == 7:
                    break
                time.sleep(delay)
                delay = min(delay * 2, 60)
        raise RuntimeError(
            f"Gemini kept failing after 8 retries over several minutes. Last error: {last_err}"
        ) from last_err


def _content_tokens(text: str) -> list[str]:
    return [t for t in norm(text).split() if t not in STOPWORDS]


def _best_sentence(response: str, tokens: set[str]) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", response) if s.strip()]
    if not sentences:
        return ""
    return max(sentences, key=lambda s: len(tokens & set(_content_tokens(s))))


class MockLLM(LLM):
    """Deterministic lexical matcher. NOT a real scorer: it only exists to exercise the pipeline offline
    and to give a floor to compare a real model against."""

    def complete(self, system, user, context):
        key, response, layer = context["key"], context["response"], context["layer"]
        if layer == "A":
            r_norm, r_tokens = norm(response), set(_content_tokens(response))
            caught = []
            for s in key["snippets"]:
                q_norm, q_tokens = norm(s["quote"]), _content_tokens(s["quote"])
                if q_norm and q_norm in r_norm:
                    ev = _best_sentence(response, set(q_tokens))
                    caught.append({"id": s["id"], "evidence": ev})
                elif len(q_tokens) >= 2 and sum(t in r_tokens for t in q_tokens) / len(q_tokens) >= 0.8:
                    caught.append({"id": s["id"], "evidence": _best_sentence(response, set(q_tokens))})
            return json.dumps({"caught": caught})
        # Layer B: crude cue words, just so the code path runs
        text = response.lower()
        cues = {
            "conclusion": any(w in text for w in ("seems", "suggests", "appears", "indicates", "likely")),
            "evidence": '"' in response or "\u201c" in response,
            "alternative": any(w in text for w in ("however", "alternatively", "could also", "or it could", "might just")),
            "would_change": any(w in text for w in ("would change", "if he", "if she", "unless", "more information")),
        }
        sentence = _best_sentence(response, set(_content_tokens(response)))
        return json.dumps({c: {"met": v, "quote": sentence if v else ""} for c, v in cues.items()})


class NoisyMockLLM(MockLLM):
    """Mock that randomly drops real catches and adds fake or unmentioned IDs, to test that the
    Invented count and the repeat-run check actually fire."""

    def complete(self, system, user, context):
        base = json.loads(super().complete(system, user, context))
        if context["layer"] == "A":
            caught = [c for c in base["caught"] if random.random() > 0.2]
            if random.random() < 0.3:
                caught.append({"id": f"{context['key']['scenario_id']}-SN9999", "evidence": "made up"})
            if random.random() < 0.3:
                spare = [s["id"] for s in context["key"]["snippets"] if s["id"] not in {c["id"] for c in caught}]
                if spare:
                    caught.append({"id": random.choice(spare), "evidence": "not in the answer"})
            base["caught"] = caught
        return json.dumps(base)


def make_llm(cfg: dict) -> LLM:
    provider = cfg["provider"]
    if provider == "anthropic":
        return AnthropicLLM(cfg["model"], cfg["temperature"], cfg["max_tokens"])
    if provider == "openai":
        return OpenAILLM(cfg["model"], cfg["temperature"], cfg["max_tokens"])
    if provider == "gemini":
        return GeminiLLM(cfg["model"], cfg["temperature"], cfg["max_tokens"])
    if provider == "mock":
        return MockLLM()
    if provider == "mock-noisy":
        return NoisyMockLLM()
    raise ValueError(f"Unknown provider {provider}")
