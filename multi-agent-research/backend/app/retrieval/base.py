from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class EvidenceHit:
    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    score: float
    snippet: str


class Retriever(Protocol):
    async def search(self, question: str, top_k: int) -> list[EvidenceHit]: ...
