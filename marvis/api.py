"""Composition root for the legacy /api settings routes.

Validation helpers live in their owning service and router modules.
"""

from fastapi import APIRouter

from marvis.api_settings import router as settings_router


router = APIRouter(prefix="/api")
router.include_router(settings_router)
