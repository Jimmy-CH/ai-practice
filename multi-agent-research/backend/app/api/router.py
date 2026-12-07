from fastapi import APIRouter

from app.api import documents, events, runs

router = APIRouter()
router.include_router(documents.router)
router.include_router(runs.router)
router.include_router(events.router)
