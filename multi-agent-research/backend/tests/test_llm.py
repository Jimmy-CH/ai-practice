import json

import httpx
import pytest

from app.services.llm import DeepSeekClient, FakeLLM, LLMError


def _client(handler):
    return DeepSeekClient(
        api_key="test-key",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
        timeout=5,
        transport=httpx.MockTransport(handler),
    )


async def test_complete_returns_content():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["model"] == "deepseek-chat"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    assert await _client(handler).complete("system", "user") == "hello"


async def test_json_mode_sets_response_format():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    await _client(handler).complete("system", "user", json_mode=True)
    assert captured["response_format"] == {"type": "json_object"}


async def test_network_error_maps_to_unreachable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(LLMError) as error:
        await _client(handler).complete("s", "u")
    assert error.value.code == "llm_unreachable"


async def test_non_200_maps_to_bad_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(LLMError) as error:
        await _client(handler).complete("s", "u")
    assert error.value.code == "llm_bad_response"


async def test_broken_structure_maps_to_bad_response():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    with pytest.raises(LLMError) as error:
        await _client(handler).complete("s", "u")
    assert error.value.code == "llm_bad_response"


async def test_fake_llm_routes_by_marker():
    llm = FakeLLM({"ROLE=planner": '{"sub_questions": ["q1"]}'}, default="{}")
    assert await llm.complete("你是规划助手（ROLE=planner）", "主题") == '{"sub_questions": ["q1"]}'
    assert await llm.complete("其他", "其他") == "{}"
    assert len(llm.calls) == 2
