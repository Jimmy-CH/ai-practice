import json
import re
from typing import Any, Callable

from app.services.llm import LLMClient


class AgentOutputError(ValueError):
    pass


def strip_fence(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_json(raw: str) -> Any:
    try:
        return json.loads(strip_fence(raw))
    except json.JSONDecodeError as exc:
        raise AgentOutputError(f"模型输出不是合法 JSON：{exc}") from exc


Validator = Callable[[Any], Any]


class JsonAgent:
    def __init__(self, llm: LLMClient, prompt: str, validator: Validator):
        self._llm = llm
        self._prompt = prompt
        self._validator = validator

    async def run(self, payload: dict) -> Any:
        last_error: Exception | None = None
        for _ in range(2):
            raw = await self._llm.complete(
                system=self._prompt,
                user=json.dumps(payload, ensure_ascii=False),
                json_mode=True,
            )
            try:
                return self._validator(parse_json(raw))
            except AgentOutputError as exc:
                last_error = exc
        raise AgentOutputError(f"重试后仍无效：{last_error}")
