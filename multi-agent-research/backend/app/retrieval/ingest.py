import io
from dataclasses import dataclass

from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document
from app.retrieval.chunker import TextChunker


@dataclass(frozen=True)
class ParsedPage:
    page: int | None
    text: str


class IngestError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


ALLOWED_EXTENSIONS = frozenset({"pdf", "txt", "md"})


def file_ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def extract_pages(filename: str, data: bytes) -> list[ParsedPage]:
    ext = file_ext(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise IngestError("unsupported_file", f"不支持的格式：{ext or '未知'}")
    if ext == "pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                raise IngestError("parse_failed", "PDF 已加密")
            return [
                ParsedPage(page=index + 1, text=(page.extract_text() or ""))
                for index, page in enumerate(reader.pages)
            ]
        except IngestError:
            raise
        except Exception as exc:
            raise IngestError("parse_failed", f"PDF 解析失败：{exc}") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise IngestError("parse_failed", "文本编码无法识别") from exc
    return [ParsedPage(page=None, text=text)]


async def ingest_document(
    session: AsyncSession, filename: str, data: bytes, chunker: TextChunker
) -> Document:
    pages = extract_pages(filename, data)
    rows: list[Chunk] = []
    position = 0
    for page in pages:
        for piece in chunker.split(page.text):
            rows.append(
                Chunk(position=position, page=page.page, start=piece.start, end=piece.end, text=piece.text)
            )
            position += 1
    if not rows:
        raise IngestError("empty_document", "没有可提取的文本")
    document = Document(
        filename=filename,
        ext=file_ext(filename),
        size_bytes=len(data),
        char_count=sum(len(page.text) for page in pages),
        chunk_count=len(rows),
    )
    session.add(document)
    await session.flush()
    for row in rows:
        row.document_id = document.id
        session.add(row)
    await session.commit()
    await session.refresh(document)
    return document
