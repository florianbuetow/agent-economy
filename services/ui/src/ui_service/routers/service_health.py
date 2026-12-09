"""Service-health route handlers (read-only)."""

from fastapi import APIRouter

from ui_service.core.deps import HealthMonitor
from ui_service.core.state import get_app_state
from ui_service.schemas import ServiceHealthEntry, ServiceHealthResponse
from ui_service.services.database import to_iso

router = APIRouter()


@router.get("/services/health", response_model=ServiceHealthResponse)
async def get_service_health(monitor: HealthMonitor) -> ServiceHealthResponse:
    """Return the measured state of the seven services."""
    report = await monitor.check(get_app_state().db)
    return ServiceHealthResponse(
        checked_at=to_iso(report.checked_at),
        poll_interval_seconds=report.poll_interval_seconds,
        services=[
            ServiceHealthEntry(
                id=service.id,
                name=service.name,
                state=service.state,
                detail=service.detail,
                checked_at=to_iso(service.checked_at),
                last_healthy_at=(
                    None if service.last_healthy_at is None else to_iso(service.last_healthy_at)
                ),
            )
            for service in report.services
        ],
    )
