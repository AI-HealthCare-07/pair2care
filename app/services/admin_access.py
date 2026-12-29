"""운영진 접속기록 (api.md 14-13). 권한을 확인할 때 한 행을 넣고(start_access), 응답이 정해지면 결과를 채움(finish_access).

넣지 못하면 조회는 통과시키고, 변경과 삭제는 실행하지 않음 : 누가 했는지 모르는 변경을 남기지 않으려고.
"""

from typing import Any, Final

from fastapi import HTTPException, Request, status

from app.core import default_logger
from app.dtos.admin import AccessLogQuery
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_access_logs import AdminAccessLog, AdminAction
from app.services.health_log_rules import kst_day_range
from app.services.meal_feedback_rules import as_kst

PAGE_SIZE: Final = 20
MAX_BIGINT: Final = 2**63 - 1
IP_LENGTH: Final = 45
LOG_FAILED_DETAIL: Final = "접속기록을 남기지 못해서 처리하지 않았어요. 잠시 뒤 다시 시도해 주세요."


async def start_access(request: Request, user_id: int, *, is_allowed: bool) -> None:
    action = AdminAction(request.scope["route"].name.upper())
    try:
        log = await AdminAccessLog.create(
            user_id=user_id, target_id=await find_target(request, action), action=action, ip=client_ip(request)
        )
    except Exception as error:  # DB 오류 종류가 여럿이라 다 잡음
        default_logger.error("접속기록 저장 실패 : action=%s user_id=%s %s", action, user_id, type(error).__name__)
        is_read = request.method == "GET" or action == AdminAction.SEARCH_MEMBERS
        if is_allowed and not is_read:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, LOG_FAILED_DETAIL) from error
        return
    request.state.access_log_id = log.id


async def finish_access(request: Request, status_code: int) -> None:
    """실패해도 응답은 그대로 둠 (이미 처리가 끝남). 그 행은 결과 모름으로 남음."""
    log_id = getattr(request.state, "access_log_id", None)
    if log_id is None:
        return
    try:
        await save_status(log_id, status_code)
    except Exception as error:
        default_logger.error("접속기록 결과 저장 실패 : id=%s %s", log_id, type(error).__name__)


async def save_status(log_id: int, status_code: int) -> None:
    await AdminAccessLog.filter(id=log_id).update(status_code=status_code)


async def find_target(request: Request, action: AdminAction) -> int | None:
    """주소에 있는 회원 번호. 삭제 처리는 요청 번호로 회원을 찾음."""
    params = request.path_params
    if action in (AdminAction.PROCESS_DELETION_REQUEST, AdminAction.RESOLVE_MAIL_CHECK):
        request_id = to_id(params["request_id"])
        row = await AccountDeletionRequest.get_or_none(id=request_id) if request_id else None
        return row.user_id if row else None
    return to_id(params.get("member_id", ""))


def to_id(text: str) -> int | None:
    """입력 검사 전이라 숫자가 아니거나 너무 큰 값이 올 수 있음."""
    if not text.isdecimal() or len(text) > len(str(MAX_BIGINT)) or int(text) > MAX_BIGINT:
        return None
    return int(text)


def client_ip(request: Request) -> str | None:
    """X-Real-IP는 nginx가 실제 접속 주소로 덮어씀. X-Forwarded-For는 사용자가 값을 붙일 수 있어 쓰지 않음."""
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else None)
    return ip[:IP_LENGTH] if ip else None


class AdminAccessService:
    async def list_logs(self, query: AccessLogQuery, own_id: int | None) -> dict[str, Any]:
        """14-13 최신부터 PAGE_SIZE개. own_id는 지금 이 요청의 기록 (아직 결과가 없어서 뺌)."""
        rows = AdminAccessLog.all()
        if own_id is not None:
            rows = rows.exclude(id=own_id)
        if query.user_id is not None:
            rows = rows.filter(user_id=query.user_id)
        if query.date_from is not None:
            rows = rows.filter(created_at__gte=kst_day_range(query.date_from)[0])
        if query.date_to is not None:
            rows = rows.filter(created_at__lt=kst_day_range(query.date_to)[1])
        if query.cursor is not None:
            rows = rows.filter(id__lt=query.cursor)
        logs = await rows.order_by("-id").limit(PAGE_SIZE + 1)
        page = logs[:PAGE_SIZE]
        return {
            "items": [log_item(log) for log in page],
            "next_cursor": page[-1].id if len(logs) > PAGE_SIZE else None,
        }


def log_item(log: AdminAccessLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "user_id": log.user_id,
        "target_id": log.target_id,
        "action": log.action,
        "ip": log.ip,
        "status_code": log.status_code,
        "created_at": as_kst(log.created_at).isoformat(),
    }
