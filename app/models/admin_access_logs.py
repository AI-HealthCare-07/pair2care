"""운영진 접속기록 (api.md 14-13, 12/23). 관리자 API를 부를 때마다 한 행, 고치거나 지우는 API는 없음."""

from enum import StrEnum

from tortoise import fields, models


class AdminAction(StrEnum):
    """한 일. 값은 admin_routers.py의 함수 이름을 대문자로 쓴 것 → 함수 이름을 바꾸면 예전 기록과 어긋나니 같이 살필 것."""

    GET_SUMMARY = "GET_SUMMARY"
    GET_USAGE = "GET_USAGE"
    LIST_MEALS = "LIST_MEALS"
    PUT_MEAL_LABEL = "PUT_MEAL_LABEL"
    LIST_FOOD_CANDIDATES = "LIST_FOOD_CANDIDATES"
    PUT_FOOD_CANDIDATE = "PUT_FOOD_CANDIDATE"
    LIST_DELETION_REQUESTS = "LIST_DELETION_REQUESTS"
    PROCESS_DELETION_REQUEST = "PROCESS_DELETION_REQUEST"
    RESOLVE_MAIL_CHECK = "RESOLVE_MAIL_CHECK"
    LIST_MEMBERS = "LIST_MEMBERS"
    SEARCH_MEMBERS = "SEARCH_MEMBERS"
    GET_MEMBER = "GET_MEMBER"
    LIST_MANAGERS = "LIST_MANAGERS"
    CHANGE_ADMIN_ROLE = "CHANGE_ADMIN_ROLE"
    LIST_ROLE_EVENTS = "LIST_ROLE_EVENTS"
    LIST_ACCESS_LOGS = "LIST_ACCESS_LOGS"


class AdminAccessLog(models.Model):
    """이메일, 닉네임, 검색어, 요청과 응답 본문은 적지 않음. 계정이 지워져도 남게 users와 외래키로 묶지 않음."""

    id = fields.BigIntField(primary_key=True)
    user_id = fields.BigIntField(db_index=True)  # 요청한 사람. 권한이 없어 403이 된 회원도 남음
    target_id = fields.BigIntField(null=True)  # 대상 회원. 목록처럼 한 명이 아니면 null
    action = fields.CharEnumField(enum_type=AdminAction, max_length=40)
    ip = fields.CharField(max_length=45, null=True)
    status_code = fields.SmallIntField(null=True)  # null은 결과 모름 (처리 중 서버가 꺼짐 등)
    created_at = fields.DatetimeField(auto_now_add=True, db_index=True)

    class Meta:
        table = "admin_access_logs"
