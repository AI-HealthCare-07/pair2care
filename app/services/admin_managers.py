"""14장 백오피스 관리자 현황 (api.md 14-10). 총괄만. 역할은 아직 운영 DB에서 지정함 (operations.md 2장)."""

from typing import Any, Final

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
        return {
            "items": [manager_item(user) for user in page],
            "next_cursor": page[-1].id if len(users) > PAGE_SIZE else None,
            "manager_counts": await self.role_counts(),
            # 막힌 계정에 역할이 남은 수. 0이 아니면 화면이 총괄에게 점검하라고 알림
            "inactive_manager_count": await User.filter(is_active=False, admin_role__isnull=False).count(),
        }


def manager_item(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "nickname": user.nickname,
        "email": user.email,
        "admin_role": user.admin_role,
        "last_login": as_kst(user.last_login).isoformat() if user.last_login else None,
        # 지정 기록이 아직 없음 (운영 DB에서 직접 지정). 가입일이나 수정일로 대신하지 않음
        "role_assigned_at": None,
    }
