from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models import Chunk
from app.retrieval.chunker import TextChunker
from app.retrieval.ingest import IngestError, extract_pages, ingest_document


FIXTURE = Path(__file__).parent / "fixtures" / "sample.pdf"


def test_extract_txt_has_no_page():
    pages = extract_pages("notes.txt", "你好，检索增强生成".encode("utf-8"))
    assert len(pages) == 1
    assert pages[0].page is None
    assert "检索增强生成" in pages[0].text


def test_extract_markdown():
    pages = extract_pages("readme.md", b"# Title\n\nbody")
    assert pages[0].text.startswith("# Title")


def test_pdf_pages_keep_page_numbers():
    pages = extract_pages("sample.pdf", FIXTURE.read_bytes())
    assert pages and pages[0].page == 1
    assert "Retrieval" in pages[0].text


def test_unsupported_extension():
    with pytest.raises(IngestError) as error:
        extract_pages("a.docx", b"x")
    assert error.value.code == "unsupported_file"


def test_broken_pdf():
    with pytest.raises(IngestError) as error:
        extract_pages("a.pdf", b"not a pdf")
    assert error.value.code == "parse_failed"


async def test_ingest_document_creates_chunks(db_session):
    data = ("检索增强生成" * 100).encode("utf-8")
    document = await ingest_document(db_session, "big.txt", data, TextChunker(size=100, overlap=20))
    assert document.filename == "big.txt"
    assert document.ext == "txt"
    assert document.chunk_count > 1
    stored = (
        await db_session.execute(
            select(func.count(Chunk.id)).where(Chunk.document_id == document.id)
        )
    ).scalar_one()
    assert stored == document.chunk_count


async def test_empty_document_rejected(db_session):
    with pytest.raises(IngestError) as error:
        await ingest_document(db_session, "blank.txt", b"   \n", TextChunker())
    assert error.value.code == "empty_document"
