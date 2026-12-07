from fastapi import APIRouter

from app.api import documents, runs

router = APIRouter()
router.include_router(documents.router)
router.include_router(runs.router)
