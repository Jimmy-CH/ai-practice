import asyncio
from typing import Protocol

import httpx

from app.config import settings


class LLMError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class LLMClient(Protocol):
    async def complete(self, system: str, user: str, *, json_mode: bool = False) -> str: ...


class DeepSeekClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.transport = transport

    async def complete(self, system: str, user: str, *, json_mode: bool = False) -> str:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.HTTPError as exc:
            raise LLMError("llm_unreachable", f"DeepSeek 请求失败：{exc}") from exc
        if response.status_code != 200:
            raise LLMError("llm_bad_response", f"DeepSeek 返回 {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("llm_bad_response", "DeepSeek 响应结构异常") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMError("llm_bad_response", "DeepSeek 返回空内容")
        return content


class FakeLLM:
    def __init__(self, responses: dict[str, str] | None = None, default: str = "{}", delay: float = 0.0):
        self.responses = responses or {}
        self.default = default
        self.delay = delay
        self.calls: list[dict] = []

    async def complete(self, system: str, user: str, *, json_mode: bool = False) -> str:
        if self.delay:
            await asyncio.sleep(self.delay)
        self.calls.append({"system": system, "user": user, "json_mode": json_mode})
        for marker, response in self.responses.items():
            if marker in system or marker in user:
                return response
        return self.default


def llm_configured() -> bool:
    return bool(settings.DEEPSEEK_API_KEY.strip())


def get_llm() -> LLMClient:
    return DeepSeekClient(
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
        model=settings.DEEPSEEK_MODEL,
        timeout=settings.LLM_TIMEOUT,
    )
