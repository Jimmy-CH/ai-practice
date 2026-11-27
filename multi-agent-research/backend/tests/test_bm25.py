from app.models import Chunk, Document
from app.retrieval.bm25 import BM25Index, IndexedChunk, SqlBM25Retriever


def _chunk(chunk_id: str, text: str, page: int | None = None) -> IndexedChunk:
    return IndexedChunk(chunk_id=chunk_id, document_id="doc", filename="f.txt", page=page, text=text)


def test_ranking_prefers_more_term_hits():
    # 三篇 token 数均为 7（avgdl=7），排除 b=0.75 长度归一化干扰；c1 检索词频 2 > c3 的 1
    index = BM25Index()
    index.build([
        _chunk("c1", "检索增强生成检索"),
        _chunk("c2", "本文讨论天气预报"),
        _chunk("c3", "检索增强生成天气"),
    ])
    results = index.search("检索增强生成", 5)
    assert [hit.chunk_id for hit, _ in results][:2] == ["c1", "c3"]
    assert results[0][1] > results[1][1]


def test_empty_index_returns_empty():
    assert BM25Index().search("检索", 5) == []


def test_empty_query_returns_empty():
    index = BM25Index()
    index.build([_chunk("c1", "检索增强生成")])
    assert index.search("！？", 5) == []


def test_tie_breaks_by_chunk_id():
    index = BM25Index()
    index.build([_chunk("b", "检索增强"), _chunk("a", "检索增强")])
    results = index.search("检索", 5)
    assert [hit.chunk_id for hit, _ in results] == ["a", "b"]


def test_top_k_truncates():
    index = BM25Index()
    index.build([_chunk(f"c{i}", "检索增强生成") for i in range(6)])
    assert len(index.search("检索", 2)) == 2


def test_close_scores_keep_higher_score_first():
    """分数接近时不得因四舍五入并同分而被 chunk_id 挤掉 Top-K。"""
    index = BM25Index()
    index.build([_chunk(f"a{i}", "检索 " * 100) for i in range(5)] + [_chunk("z", "检索 " * 101)])
    results = index.search("检索", 5)
    assert results[0][0].chunk_id == "z"


async def test_sql_retriever_reads_database(session_factory):
    async with session_factory() as session:
        doc = Document(filename="guide.txt", ext="txt", size_bytes=10, char_count=10, chunk_count=2)
        session.add(doc)
        await session.flush()
        session.add(Chunk(document_id=doc.id, position=0, page=None, start=0, end=20, text="检索增强生成是一种常见方案"))
        session.add(Chunk(document_id=doc.id, position=1, page=2, start=20, end=40, text="天气预报与股票行情"))
        await session.commit()

    retriever = SqlBM25Retriever(session_factory)
    hits = await retriever.search("检索增强", 5)
    assert len(hits) == 1
    assert hits[0].filename == "guide.txt"
    assert hits[0].snippet.startswith("检索增强生成")
    assert hits[0].score > 0
