import json
import re

from app.agents.base import AgentOutputError
from app.agents.prompts import WRITER_PROMPT
from app.services.llm import LLMClient


class Writer:
    def __init__(self, llm: LLMClient):
        self._llm = llm

    async def write(self, topic: str, points: list[dict], evidence: list[dict]) -> str:
        raw = await self._llm.complete(
            system=WRITER_PROMPT,
            user=json.dumps({"topic": topic, "points": points, "evidence": evidence}, ensure_ascii=False),
            json_mode=False,
        )
        report = raw.strip()
        if not report:
            raise AgentOutputError("报告为空")
        if not re.search(r"\[\d+\]", report):
            raise AgentOutputError("报告缺少引用编号")
        return report
