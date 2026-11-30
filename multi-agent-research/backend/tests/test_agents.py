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


from app.agents.reviewer import Reviewer
from app.agents.writer import Writer


async def test_writer_requires_citation():
    llm = FakeLLM({"ROLE=writer": "这是一篇没有任何引用的报告。"})
    with pytest.raises(AgentOutputError):
        await Writer(llm).write("主题", [{"text": "要点"}], [{"rank": 1, "filename": "a.txt"}])


async def test_writer_returns_markdown():
    llm = FakeLLM({"ROLE=writer": "# 报告\n\nRAG 结合检索与生成 [1]。"})
    report = await Writer(llm).write("主题", [{"text": "要点"}], [{"rank": 1, "filename": "a.txt"}])
    assert report.startswith("# 报告")


async def test_reviewer_accepts_empty_issues():
    llm = FakeLLM({"ROLE=reviewer": '{"issues": [], "summary": "未发现问题"}'})
    result = await Reviewer(llm).review("报告 [1]", [{"rank": 1, "filename": "a.txt"}])
    assert result.issues == []
    assert result.summary == "未发现问题"


async def test_reviewer_rejects_unknown_severity():
    llm = FakeLLM({
        "ROLE=reviewer": '{"issues": [{"severity": "fatal", "claim": "x", "problem": "y", "suggestion": "z"}], "summary": ""}'
    })
    with pytest.raises(AgentOutputError):
        await Reviewer(llm).review("报告 [1]", [{"rank": 1, "filename": "a.txt"}])


@pytest.mark.parametrize("severity_json", ["[]", "{}"])
async def test_reviewer_rejects_non_string_severity(severity_json):
    """severity 是数组/对象时不可哈希，必须仍走 AgentOutputError 而不是 TypeError。"""
    payload = (
        '{"issues": [{"severity": ' + severity_json + ', "claim": "x", "problem": "y", '
        '"suggestion": "z"}], "summary": ""}'
    )
    llm = FakeLLM({"ROLE=reviewer": payload})
    with pytest.raises(AgentOutputError):
        await Reviewer(llm).review("报告 [1]", [{"rank": 1, "filename": "a.txt"}])
    assert len(llm.calls) == 2
