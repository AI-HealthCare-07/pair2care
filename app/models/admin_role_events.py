"""관리자 역할 변경 이력 (api.md 14-11, 14-12, 12/22). 역할이 바뀔 때마다 한 행, 고치거나 지우지 않음."""

from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

from app.models.users import AdminRole

if TYPE_CHECKING:
    from app.models.users import User


class RoleChangeReason(StrEnum):
    ASSIGN = "ASSIGN"  # 일반 회원을 관리자로 지정
    DUTY_CHANGE = "DUTY_CHANGE"  # 운영과 조회 사이 변경
    REVOKE = "REVOKE"  # 회수
    DELETION_REQUEST = "DELETION_REQUEST"  # 계정 삭제를 준비하려고 회수


class AdminRoleEvent(models.Model):
    """이메일, 닉네임은 옮겨 적지 않음 (탈퇴한 뒤에도 번호만 남게). users 행은 지우지 않아서 번호는 늘 이어짐."""

    id = fields.BigIntField(primary_key=True)
    actor: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="given_role_events", on_delete=fields.CASCADE
    )
    target: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="role_events", on_delete=fields.CASCADE
    )
    old_role = fields.CharEnumField(enum_type=AdminRole, max_length=20, null=True)  # null은 일반 회원
    new_role = fields.CharEnumField(enum_type=AdminRole, max_length=20, null=True)
    reason_code = fields.CharEnumField(enum_type=RoleChangeReason, max_length=20)
    resulting_version = fields.IntField()  # 바꾼 뒤의 users.role_version
    changed_at = fields.DatetimeField(auto_now_add=True, db_index=True)

    actor_id: int
    target_id: int

    class Meta:
        table = "admin_role_events"
        unique_together = (("target", "resulting_version"),)
