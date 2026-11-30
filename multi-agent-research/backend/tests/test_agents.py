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


from app.agents.analyst import Analyst
from app.agents.researcher import Researcher
from app.retrieval.base import EvidenceHit


class StaticRetriever:
    def __init__(self, hits: list[EvidenceHit]):
        self.hits = hits
        self.calls: list[tuple[str, int]] = []

    async def search(self, question: str, top_k: int) -> list[EvidenceHit]:
        self.calls.append((question, top_k))
        return self.hits[:top_k]


def _hit(chunk_id: str, score: float) -> EvidenceHit:
    return EvidenceHit(chunk_id=chunk_id, document_id="d", filename="f.txt", page=1, score=score, snippet="snippet")


async def test_researcher_passes_top_k():
    retriever = StaticRetriever([_hit("c1", 1.0), _hit("c2", 0.5)])
    hits = await Researcher(retriever, top_k=2).research("什么是 RAG")
    assert [hit.chunk_id for hit in hits] == ["c1", "c2"]
    assert retriever.calls == [("什么是 RAG", 2)]


async def test_analyst_flags_out_of_range_evidence():
    llm = FakeLLM({
        "ROLE=analyst": '{"points": [{"text": "RAG 结合检索与生成", "evidence": [1, 9]}]}'
    })
    result = await Analyst(llm).analyze("什么是 RAG", [{"rank": 1, "text": "证据"}])
    assert result.points[0].text == "RAG 结合检索与生成"
    assert result.points[0].evidence == [1, 9]
    assert result.out_of_range == [9]


async def test_analyst_requires_points():
    llm = FakeLLM({"ROLE=analyst": '{"points": []}'})
    with pytest.raises(AgentOutputError):
        await Analyst(llm).analyze("q", [{"rank": 1, "text": "证据"}])
