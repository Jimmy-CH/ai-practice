from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import api_error
from app.config import settings
from app.database import get_db
from app.models import Document
from app.retrieval.chunker import TextChunker
from app.retrieval.ingest import IngestError, ingest_document
from app.schemas import DocumentOut

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("", status_code=201, response_model=DocumentOut)
async def upload_document(file: UploadFile = File(...), session: AsyncSession = Depends(get_db)):
    if not file.filename:
        raise api_error(400, "unsupported_file", "缺少文件名")
    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise api_error(400, "file_too_large", f"文件超过 {settings.MAX_UPLOAD_MB}MB")
    try:
        document = await ingest_document(
            session,
            file.filename,
            data,
            TextChunker(settings.CHUNK_SIZE, settings.CHUNK_OVERLAP),
        )
    except IngestError as exc:
        raise api_error(400, exc.code, str(exc)) from exc
    return DocumentOut.model_validate(document)


@router.get("", response_model=list[DocumentOut])
async def list_documents(session: AsyncSession = Depends(get_db)):
    rows = (
        await session.execute(select(Document).order_by(Document.created_at.desc()))
    ).scalars().all()
    return [DocumentOut.model_validate(row) for row in rows]


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: str, session: AsyncSession = Depends(get_db)):
    document = await session.get(Document, document_id)
    if document is None:
        raise api_error(404, "document_not_found", "文档不存在")
    await session.delete(document)
    await session.commit()
