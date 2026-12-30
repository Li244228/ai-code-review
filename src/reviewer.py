"""Call the LLM with prompt.yaml and return validated issues."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from openai import OpenAI
from pydantic import BaseModel, Field

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompt.yaml"
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


class Issue(BaseModel):
    file: str
    line: int
    category: Literal["null_pointer", "security", "logic"]
    severity: Literal["high", "medium", "low"]
    confidence: float = Field(ge=0, le=1)
    message: str
    suggestion: str


class ReviewResult(BaseModel):
    issues: list[Issue] = []


class ReviewError(Exception):
    """The model output could not be turned into a valid ReviewResult."""


@dataclass
class Settings:
    api_key: str
    model: str = "gpt-4o-mini"
    base_url: str | None = None
    confidence_threshold: float = 0.6
    max_issues: int = 10
    max_tokens: int = 1500
    timeout: float = 60.0
    json_mode: bool = True
    language: str = "Japanese"

    @classmethod
    def from_env(cls) -> Settings:
        e = os.environ
        return cls(
            api_key=e["LLM_API_KEY"],
            model=e.get("LLM_MODEL") or cls.model,
            base_url=e.get("LLM_BASE_URL") or None,
            confidence_threshold=float(e.get("CONFIDENCE_THRESHOLD") or cls.confidence_threshold),
            max_issues=int(e.get("MAX_ISSUES") or cls.max_issues),
            max_tokens=int(e.get("MAX_TOKENS") or cls.max_tokens),
            timeout=float(e.get("LLM_TIMEOUT") or cls.timeout),
            json_mode=(e.get("LLM_JSON_MODE", "1") != "0"),   # set 0 for providers without JSON mode
            language=e.get("LLM_OUTPUT_LANG") or cls.language,
        )


def parse_result(raw: str) -> ReviewResult:
    """Tolerate code fences / stray text around the JSON object. Raises ValueError on failure."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in output")
    return ReviewResult.model_validate(json.loads(text[start:end + 1]))


def select_top(issues: list[Issue], limit: int) -> list[Issue]:
    ordered = sorted(issues, key=lambda i: (SEVERITY_ORDER[i.severity], -i.confidence))
    return ordered[:limit]


class Reviewer:
    def __init__(self, settings: Settings):
        self.s = settings
        self.client = OpenAI(api_key=settings.api_key, base_url=settings.base_url, timeout=settings.timeout)
        self.prompt = yaml.safe_load(PROMPT_PATH.read_text(encoding="utf-8"))

    def _messages(self, diff_text: str) -> list[dict]:
        p = self.prompt
        msgs = [{"role": "system", "content": p["system"].replace("{language}", self.s.language)}]
        for ex in p.get("few_shot", []):
            msgs.append({"role": "user", "content": p["user_template"].replace("{diff}", ex["diff"].rstrip())})
            msgs.append({"role": "assistant", "content": ex["output"].strip()})
        msgs.append({"role": "user", "content": p["user_template"].replace("{diff}", diff_text)})
        return msgs

    def review(self, diff_text: str) -> tuple[list[Issue], dict]:
        """Returns (issues above the confidence threshold, token usage). Retries once on bad output."""
        messages = self._messages(diff_text)
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        kwargs = {"model": self.s.model, "temperature": 0.1, "max_tokens": self.s.max_tokens}
        if self.s.json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        for attempt in range(2):
            resp = self.client.chat.completions.create(messages=messages, **kwargs)
            if resp.usage:
                usage["prompt_tokens"] += resp.usage.prompt_tokens
                usage["completion_tokens"] += resp.usage.completion_tokens
            raw = resp.choices[0].message.content or ""
            try:
                result = parse_result(raw)
                break
            except ValueError:                       # includes JSONDecodeError and pydantic errors
                if attempt == 1:
                    raise ReviewError("model output failed validation twice") from None
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": self.prompt["retry_message"]},
                ]
        kept = [i for i in result.issues if i.confidence >= self.s.confidence_threshold]
        print(f"[ai-code-review] filtered by confidence: {len(result.issues) - len(kept)}")
        return kept, usage


_default: Reviewer | None = None


def review(diff_text: str) -> tuple[list[Issue], dict]:
    """Convenience wrapper used by eval/run_eval.py (settings come from environment variables)."""
    global _default
    if _default is None:
        _default = Reviewer(Settings.from_env())
    return _default.review(diff_text)
