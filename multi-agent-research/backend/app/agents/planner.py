from dataclasses import dataclass
from typing import Any

from app.agents.base import AgentOutputError, JsonAgent
from app.agents.prompts import PLANNER_PROMPT
from app.services.llm import LLMClient


@dataclass(frozen=True)
class PlanResult:
    sub_questions: list[str]
    rationale: str


def _validate(data: Any) -> PlanResult:
    if not isinstance(data, dict):
        raise AgentOutputError("顶层必须是对象")
    raw = data.get("sub_questions")
    if not isinstance(raw, list):
        raise AgentOutputError("sub_questions 必须是数组")
    questions: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise AgentOutputError("子问题必须是字符串")
        text = item.strip()
        if text and text not in questions:
            questions.append(text)
    if not 1 <= len(questions) <= 8:
        raise AgentOutputError("子问题数量必须在 1-8 之间")
    rationale = data.get("rationale", "")
    return PlanResult(sub_questions=questions, rationale=rationale if isinstance(rationale, str) else "")


class Planner:
    def __init__(self, llm: LLMClient):
        self._agent = JsonAgent(llm, PLANNER_PROMPT, _validate)

    async def plan(self, topic: str, library: list[dict]) -> PlanResult:
        return await self._agent.run({"topic": topic, "library": library})
