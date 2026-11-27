import pytest

from app.agents.base import AgentOutputError, parse_json, strip_fence
from app.agents.planner import Planner
from app.services.llm import FakeLLM


class SequenceLLM:
    """按顺序返回预设内容，用于验证重试。"""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls = 0

    async def complete(self, system: str, user: str, *, json_mode: bool = False) -> str:
        self.calls += 1
        return self.responses.pop(0)


def test_strip_fence_removes_json_block():
    assert strip_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert strip_fence('{"a": 1}') == '{"a": 1}'


def test_parse_json_rejects_plain_text():
    with pytest.raises(AgentOutputError):
        parse_json("这不是 JSON")


async def test_planner_dedupes_and_trims():
    llm = FakeLLM({
        "ROLE=planner": '{"sub_questions": [" 什么是 RAG ", "什么是 RAG", "", "BM25 怎么算"], "rationale": "先定义再比较"}'
    })
    result = await Planner(llm).plan("RAG 调研", [{"filename": "a.pdf", "chunks": 3}])
    assert result.sub_questions == ["什么是 RAG", "BM25 怎么算"]
    assert result.rationale == "先定义再比较"


async def test_planner_rejects_empty_questions():
    llm = FakeLLM({"ROLE=planner": '{"sub_questions": ["  ", ""]}'})
    with pytest.raises(AgentOutputError):
        await Planner(llm).plan("主题", [])


async def test_planner_retries_once_on_bad_json():
    llm = SequenceLLM(["not json", '{"sub_questions": ["q1"]}'])
    result = await Planner(llm).plan("主题", [])
    assert result.sub_questions == ["q1"]
    assert llm.calls == 2


async def test_planner_gives_up_after_retry():
    llm = SequenceLLM(["bad", "still bad"])
    with pytest.raises(AgentOutputError):
        await Planner(llm).plan("主题", [])
    assert llm.calls == 2
