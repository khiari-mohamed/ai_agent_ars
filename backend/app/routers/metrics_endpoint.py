from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from app.core.metrics import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
from app.models.db.user import User
from app.routers.dependencies import require_role

router = APIRouter(tags=["observability"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics(
    _: User = Depends(require_role("SUPERVISEUR", "ADMIN")),
) -> Response:
    """Prometheus scrape endpoint restricted to supervisor/admin roles."""
    data = generate_latest(REGISTRY)
    return Response(content=data, media_type=CONTENT_TYPE_LATEST)
