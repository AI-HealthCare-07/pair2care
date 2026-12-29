"""15-1 헬스 체크. 라우터는 받고 넘기기만, 로직은 app/services/health_check.py."""

from fastapi import APIRouter, status
from fastapi.responses import ORJSONResponse

from app.services.health_check import health_status

health_router = APIRouter(prefix="/health", tags=["health"])


@health_router.get("")
async def read_health() -> ORJSONResponse:
    """로그인 없이 부름. 모두 되면 200, 하나라도 안 되면 503 (본문 모양은 같음)."""
    result = await health_status()
    code = status.HTTP_200_OK if result["status"] == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE
    return ORJSONResponse(result, status_code=code)
