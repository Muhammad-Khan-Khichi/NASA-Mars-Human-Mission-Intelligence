"""Health-check endpoint."""

from fastapi import APIRouter, Request

from app.schemas.health import HealthResponse

router = APIRouter()


@router.get("", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """Report basic application availability."""
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        environment=settings.app_env,
        version=settings.app_version,
    )
