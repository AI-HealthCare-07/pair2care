"""14장 백오피스 관리자 현황 (api.md 14-10). 총괄만. 역할 변경은 admin_roles.py."""

from typing import Any, Final

from app.models.account_deletion_requests import AccountDeletionRequest
from app.models.admin_role_events import AdminRoleEvent
from app.models.users import AdminRole, User
from app.services.meal_feedback_rules import as_kst

PAGE_SIZE: Final = 20


class AdminManagerService:
    async def role_counts(self) -> dict[AdminRole, int]:
        """활성 관리자의 역할별 인원. 없는 역할도 0으로 줌."""
        return {role: await User.filter(is_active=True, admin_role=role).count() for role in AdminRole}

    async def list_managers(self, role: AdminRole | None, cursor: int | None) -> dict[str, Any]:
        """14-10 활성 관리자, 회원 번호 큰 순 PAGE_SIZE개."""
        rows = User.filter(is_active=True, admin_role__isnull=False)
        if role is not None:
            rows = rows.filter(admin_role=role)
        if cursor is not None:
            rows = rows.filter(id__lt=cursor)
        users = await rows.order_by("-id").limit(PAGE_SIZE + 1)
        page = users[:PAGE_SIZE]
        ids = [user.id for user in page]
        events = {
            (event.target_id, event.resulting_version): event
            for event in await AdminRoleEvent.filter(target_id__in=ids)
        }
        requests = dict(await AccountDeletionRequest.filter(user_id__in=ids).values_list("user_id", "id"))
        return {
            "items": [
                manager_item(user, events.get((user.id, user.role_version)), requests.get(user.id)) for user in page
            ],
            "next_cursor": page[-1].id if len(users) > PAGE_SIZE else None,
            "manager_counts": await self.role_counts(),
            # 막힌 계정에 역할이 남은 수. 0이 아니면 화면이 총괄에게 점검하라고 알림
            "inactive_manager_count": await User.filter(is_active=False, admin_role__isnull=False).count(),
        }


def manager_item(user: User, event: AdminRoleEvent | None, deletion_request_id: int | None) -> dict[str, Any]:
    # 지금 역할을 준 이력이 없으면(예전에 운영 DB에서 지정) null. 가입일이나 수정일로 대신하지 않음
    is_current = event is not None and event.new_role == user.admin_role
    return {
        "id": user.id,
        "nickname": user.nickname,
        "email": user.email,
        "admin_role": user.admin_role,
        "last_login": as_kst(user.last_login).isoformat() if user.last_login else None,
        "role_assigned_at": as_kst(event.changed_at).isoformat() if event and is_current else None,
        "role_version": user.role_version,
        "deletion_request_id": deletion_request_id,
    }
