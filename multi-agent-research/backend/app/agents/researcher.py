from app.retrieval.base import EvidenceHit, Retriever


class Researcher:
    def __init__(self, retriever: Retriever, top_k: int = 5):
        self._retriever = retriever
        self._top_k = top_k

    async def research(self, question: str) -> list[EvidenceHit]:
        return await self._retriever.search(question, self._top_k)
