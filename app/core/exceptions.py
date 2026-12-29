"""공통 에러 응답 (api.md 1장 "에러").

기본은 FastAPI HTTPException 그대로 `{"detail": "한국어 문구"}`.
프론트가 문구 글자가 아니라 종류로 갈라서 처리해야 하는 에러에만 AppError로 `code`를 붙임
→ `{"detail": "한국어 문구", "code": "SURVEY_VERSION_MISMATCH"}`
어느 문항인지 알려야 하는 400은 `field`도 같이 → `{"detail": ..., "code": "SURVEY_FIELD_INVALID", "field": "alcohol_amount"}`
화면에 더 보여 줄 값이 있으면 `extra`로 같은 높이에 → `{"detail": ..., "code": "CRISIS_TITLE_SHARED", "crisis_notice": {...}}`

HTTPException(detail={...})로 던지면 `{"detail": {"detail": ..., "code": ...}}`로 한 번 더 감싸지므로
AppError + 전용 핸들러로 같은 높이에 내려줌.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import ORJSONResponse


class ErrorCode(StrEnum):
    """프론트가 갈라 처리하는 에러 종류. 새로 붙이면 api.md 1장 표에도 추가."""

    SURVEY_VERSION_MISMATCH = "SURVEY_VERSION_MISMATCH"  # 3-1 → 3-6 다시 불러오기
    ONBOARDING_REQUIRED = "ONBOARDING_REQUIRED"  # 3-1·3-6 WEEKLY인데 가입 설문 없음 → S-06
    ONBOARDING_ALREADY_DONE = "ONBOARDING_ALREADY_DONE"  # 3-1 가입 설문 두 번 → 홈
    SURVEY_FIELD_INVALID = "SURVEY_FIELD_INVALID"  # 3-1 문항 규칙 위반, field 문항으로 이동
    SIGNUP_UNDER_14 = "SIGNUP_UNDER_14"  # 2-1 만 14세 미만, field=birthday
    SIGNUP_TERMS_REQUIRED = "SIGNUP_TERMS_REQUIRED"  # 2-1 필수 약관 미동의 422, field=consents
    TERMS_VERSION_MISMATCH = "TERMS_VERSION_MISMATCH"  # 2-1·2-6 약관 버전이 서버와 다름 409 → 새로고침
    CRISIS_TITLE_SHARED = (
        "CRISIS_TITLE_SHARED"  # 8-7 함께하는 챌린지 제목에 위기 표현, crisis_notice 같이 (REQ-NFR-015)
    )
    CRISIS_CHEER = "CRISIS_CHEER"  # 8-12 응원에 위기 표현, 보내지 않고 crisis_notice 같이 (REQ-NFR-015)
    CRISIS_PET_NAME = "CRISIS_PET_NAME"  # 8-14 펫 이름에 위기 표현, 저장하지 않고 crisis_notice 같이 (REQ-NFR-015)
    PAIR_STATUS_CHANGED = "PAIR_STATUS_CHANGED"  # 8-6 화면에서 본 상태와 지금 상태가 다름 → 목록 다시 불러오기 (#306)
    CHAT_DAILY_LIMIT = "CHAT_DAILY_LIMIT"  # 13-1 챗봇 하루 질문 수 50번을 다 씀
    CHECKUP_OCR_DAILY_LIMIT = "CHECKUP_OCR_DAILY_LIMIT"  # 4-6-1 결과지 인식 하루 10번을 다 씀
    MEAL_UPLOAD_DAILY_LIMIT = "MEAL_UPLOAD_DAILY_LIMIT"  # 10-1 식단 사진 하루 20장을 다 씀
    PAIR_INVITE_DAILY_LIMIT = "PAIR_INVITE_DAILY_LIMIT"  # 8-2 이메일 초대 하루 10번을 다 씀
    # 10-1·10-6 큐 등록 실패 503, meal_id 같이 → 10-4로 FAILED인지 보고 10-6 (이름은 팀 리뷰 후 확정)
    MEAL_QUEUE_FAILED = "MEAL_QUEUE_FAILED"
    REAUTH_FAILED = "REAUTH_FAILED"  # 14-11 총괄 비밀번호 틀림 403 (권한이 없는 403과 구분)
    REAUTH_LOCKED = "REAUTH_LOCKED"  # 14-11 5번 틀려 잠김 429, retry_after(초) 같이
    PROTECTED_ROLE = "PROTECTED_ROLE"  # 14-11 대상이 총괄
    DELETION_PENDING = "DELETION_PENDING"  # 14-11 삭제를 접수한 회원에게 지정, 변경 (회수는 됨)
    ROLE_CONFLICT = "ROLE_CONFLICT"  # 14-11 화면에서 본 역할과 지금 역할이 다름 → 다시 불러오기


class AppError(Exception):
    """`code`가 필요한 에러. code가 필요 없으면 HTTPException을 그대로 씀."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        code: ErrorCode,
        field: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code
        self.field = field  # 프론트가 이동할 문항 이름 (없으면 응답에서 뺌)
        self.extra = dict(extra or {})  # 화면에 더 보여 줄 값 (예: crisis_notice). detail·code·field 키는 덮지 않음


async def app_error_handler(_: Request, exc: Exception) -> ORJSONResponse:
    # Starlette 핸들러 시그니처가 Exception이라 좁혀 줌. AppError로만 등록하므로 다른 예외는 오지 않지만,
    # assert는 python -O에서 사라지므로 쓰지 않고 그대로 다시 던짐
    if not isinstance(exc, AppError):
        raise exc
    content: dict[str, Any] = {**exc.extra, "detail": exc.detail, "code": exc.code.value}
    if exc.field is not None:
        content["field"] = exc.field
    return ORJSONResponse(status_code=exc.status_code, content=content)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)
