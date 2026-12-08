from dataclasses import dataclass
from typing import Any

from app.agents.base import AgentOutputError, JsonAgent
from app.agents.prompts import ANALYST_PROMPT
from app.services.llm import LLMClient


@dataclass(frozen=True)
class Point:
    text: str
    evidence: list[int]


@dataclass(frozen=True)
class AnalysisResult:
    points: list[Point]
    out_of_range: list[int]


def _validate(data: Any) -> list[Point]:
    if not isinstance(data, dict):
        raise AgentOutputError("顶层必须是对象")
    raw = data.get("points")
    if not isinstance(raw, list) or not raw:
        raise AgentOutputError("points 必须是非空数组")
    points: list[Point] = []
    for item in raw:
        if not isinstance(item, dict):
            raise AgentOutputError("要点必须是对象")
        text = item.get("text")
        evidence = item.get("evidence")
        if not isinstance(text, str) or not text.strip():
            raise AgentOutputError("要点正文不能为空")
        if not isinstance(evidence, list) or not evidence:
            raise AgentOutputError("要点必须带证据编号")
        if any(not isinstance(rank, int) for rank in evidence):
            raise AgentOutputError("证据编号必须是整数")
        points.append(Point(text=text.strip(), evidence=list(evidence)))
    return points


class Analyst:
    def __init__(self, llm: LLMClient):
        self._agent = JsonAgent(llm, ANALYST_PROMPT, _validate)

    async def analyze(self, question: str, evidence: list[dict]) -> AnalysisResult:
        points = await self._agent.run({"question": question, "evidence": evidence})
        allowed = {item["rank"] for item in evidence}
        out_of_range = sorted({rank for point in points for rank in point.evidence if rank not in allowed})
        return AnalysisResult(points=points, out_of_range=out_of_range)
