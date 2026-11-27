import math
from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Chunk, Document
from app.retrieval.base import EvidenceHit
from app.retrieval.tokenizer import tokenize


@dataclass(frozen=True)
class IndexedChunk:
    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    text: str


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._chunks: list[IndexedChunk] = []
        self._tokens: list[list[str]] = []
        self._df: Counter[str] = Counter()
        self._avgdl = 0.0

    def build(self, chunks: Sequence[IndexedChunk]) -> None:
        self._chunks = list(chunks)
        self._tokens = [tokenize(chunk.text) for chunk in self._chunks]
        df: Counter[str] = Counter()
        for tokens in self._tokens:
            df.update(set(tokens))
        self._df = df
        total = sum(len(tokens) for tokens in self._tokens)
        self._avgdl = total / len(self._tokens) if self._tokens else 0.0

    @property
    def size(self) -> int:
        return len(self._chunks)

    def search(self, query: str, top_k: int) -> list[tuple[IndexedChunk, float]]:
        query_terms = list(dict.fromkeys(tokenize(query)))
        if not query_terms or not self._chunks:
            return []
        total_docs = len(self._chunks)
        scored: list[tuple[int, float]] = []
        for index, tokens in enumerate(self._tokens):
            counts = Counter(tokens)
            length = len(tokens)
            score = 0.0
            for term in query_terms:
                freq = counts.get(term, 0)
                if freq == 0:
                    continue
                df = self._df.get(term, 0)
                idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
                denom = freq + self.k1 * (1 - self.b + self.b * length / (self._avgdl or 1.0))
                score += idf * freq * (self.k1 + 1) / denom
            if score > 0:
                scored.append((index, round(score, 4)))
        scored.sort(key=lambda item: (-item[1], self._chunks[item[0]].chunk_id))
        return [(self._chunks[index], score) for index, score in scored[:top_k]]


class SqlBM25Retriever:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._session_factory = session_factory

    async def search(self, question: str, top_k: int) -> list[EvidenceHit]:
        async with self._session_factory() as session:
            rows = (
                await session.execute(
                    select(Chunk, Document.filename)
                    .join(Document, Chunk.document_id == Document.id)
                    .order_by(Chunk.id)
                )
            ).all()
        index = BM25Index()
        index.build(
            [
                IndexedChunk(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    filename=filename,
                    page=chunk.page,
                    text=chunk.text,
                )
                for chunk, filename in rows
            ]
        )
        return [
            EvidenceHit(
                chunk_id=hit.chunk_id,
                document_id=hit.document_id,
                filename=hit.filename,
                page=hit.page,
                score=score,
                snippet=hit.text[:120],
            )
            for hit, score in index.search(question, top_k)
        ]
