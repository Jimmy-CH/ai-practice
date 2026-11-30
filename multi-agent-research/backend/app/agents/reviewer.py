from dataclasses import dataclass
from typing import Any

from app.agents.base import AgentOutputError, JsonAgent
from app.agents.prompts import REVIEWER_PROMPT
from app.services.llm import LLMClient

SEVERITIES = frozenset({"high", "medium", "low"})


@dataclass(frozen=True)
class ReviewIssue:
    severity: str
    claim: str
    problem: str
    suggestion: str


@dataclass(frozen=True)
class ReviewResult:
    issues: list[ReviewIssue]
    summary: str


def _validate(data: Any) -> ReviewResult:
    if not isinstance(data, dict):
        raise AgentOutputError("顶层必须是对象")
    raw = data.get("issues")
    if not isinstance(raw, list):
        raise AgentOutputError("issues 必须是数组")
    issues: list[ReviewIssue] = []
    for item in raw:
        if not isinstance(item, dict):
            raise AgentOutputError("问题项必须是对象")
        severity = item.get("severity")
        if not isinstance(severity, str) or severity not in SEVERITIES:
            raise AgentOutputError("severity 必须是 high/medium/low")
        issues.append(
            ReviewIssue(
                severity=severity,
                claim=str(item.get("claim", "")),
                problem=str(item.get("problem", "")),
                suggestion=str(item.get("suggestion", "")),
            )
        )
    summary = data.get("summary", "")
    return ReviewResult(issues=issues, summary=summary if isinstance(summary, str) else "")


class Reviewer:
    def __init__(self, llm: LLMClient):
        self._agent = JsonAgent(llm, REVIEWER_PROMPT, _validate)

    async def review(self, report: str, evidence: list[dict]) -> ReviewResult:
        return await self._agent.run({"report": report, "evidence": evidence})
