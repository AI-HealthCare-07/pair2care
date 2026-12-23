"""14장 백오피스 회원 현황 (api.md 14-7~14-9). 총괄만. 조회만 하고 고치지 않음.

허용한 칸만 골라 내보냄. 이메일은 문의한 사람을 찾으려고 가리지 않음 (12/22 결정). 생년월일, 지역, 건강정보, 짝꿍, 푸시 주소는 넣지 않음.
"""

from datetime import datetime
from typing import Any, Final

from fastapi import HTTPException, status
from tortoise.expressions import Q
from tortoise.queryset import QuerySet

from app.dtos.admin import MemberKind, MemberListQuery, MemberSearchRequest
from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.notification_settings import NotificationSetting
from app.models.push_subscriptions import PushSubscription
from app.models.users import User
from app.services.admin_meals import TEST_EMAIL_DOMAIN
from app.services.health_log_rules import KST, kst_day_range
from app.services.meal_feedback_rules import as_kst
from app.services.notification_settings import effective_settings

PAGE_SIZE: Final = 20
MEMBER_NOT_FOUND_DETAIL: Final = "계정을 찾을 수 없어요."
BAD_CURSOR_DETAIL: Final = "목록 위치가 맞지 않아요. 처음부터 다시 조회해 주세요."


class AdminMemberService:
    async def summary(self) -> dict[str, int]:
        """14-0 숫자 카드용. 14-7 목록의 기본 조건과 같은 대상."""
        members = members_of(MemberKind.MEMBER)
        start, end = kst_day_range(datetime.now(KST).date())
        return {
            "member_count": await members.count(),
            "joined_today_count": await members.filter(created_at__gte=start, created_at__lt=end).count(),
        }

    async def list_members(self, query: MemberListQuery) -> dict[str, Any]:
        """14-7, 14-8 최근 가입순 PAGE_SIZE개. 커서는 마지막 회원 번호 (users 행은 지우지 않아 늘 찾을 수 있음)."""
        rows = members_of(query.kind)
        if query.joined_from is not None:
            rows = rows.filter(created_at__gte=kst_day_range(query.joined_from)[0])
        if query.joined_to is not None:
            rows = rows.filter(created_at__lt=kst_day_range(query.joined_to)[1])
        if isinstance(query, MemberSearchRequest):
            if query.member_id is not None:
                rows = rows.filter(id=query.member_id)
            else:
                rows = rows.filter(nickname__icontains=query.nickname)
        if query.cursor is not None:
            last = await User.get_or_none(id=query.cursor)
            if last is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, BAD_CURSOR_DETAIL)
            rows = rows.filter(Q(created_at__lt=last.created_at) | Q(created_at=last.created_at, id__lt=last.id))
        users = await rows.order_by("-created_at", "-id").limit(PAGE_SIZE + 1)
        page = users[:PAGE_SIZE]
        requested = await AccountDeletionRequest.filter(user_id__in=[user.id for user in page]).values_list(
            "user_id", flat=True
        )
        return {
            "items": [member_item(user, user.id in requested) for user in page],
            "next_cursor": page[-1].id if len(users) > PAGE_SIZE else None,
        }

    async def get_member(self, member_id: int) -> dict[str, Any]:
        """14-9 상세. 탈퇴, 비활성, 관리자, 없는 번호는 구분하지 않고 같은 404."""
        user = await User.get_or_none(id=member_id, is_active=True, admin_role__isnull=True)
        if user is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, MEMBER_NOT_FOUND_DETAIL)
        request = await AccountDeletionRequest.get_or_none(user_id=user.id)
        settings = effective_settings(await NotificationSetting.filter(user_id=user.id))
        return {
            **member_item(user, request is not None),
            "notifications_enabled": any(item.is_enabled for item in settings),
            "has_push_subscription": await PushSubscription.exists(user_id=user.id),
            "deletion_request_id": request.id if request else None,
            "role_version": user.role_version,
        }


def members_of(kind: MemberKind) -> QuerySet[User]:
    """활성 일반 회원. 관리자와 탈퇴한 계정은 뺌. 팀 테스트 구분은 사진 라벨링(14-1)과 같은 기준."""
    rows = User.filter(is_active=True, admin_role__isnull=True)
    if kind == MemberKind.TEST:
        return rows.filter(email__iendswith=TEST_EMAIL_DOMAIN)
    return rows.exclude(email__iendswith=TEST_EMAIL_DOMAIN)


def member_item(user: User, has_deletion_request: bool) -> dict[str, Any]:
    is_test = user.email.lower().endswith(TEST_EMAIL_DOMAIN)
    return {
        "id": user.id,
        "nickname": user.nickname,
        "email": user.email,
        "kind": MemberKind.TEST if is_test else MemberKind.MEMBER,
        "created_at": as_kst(user.created_at).isoformat(),
        "last_login": as_kst(user.last_login).isoformat() if user.last_login else None,
        "status": "DELETION_REQUESTED" if has_deletion_request else "ACTIVE",
    }
