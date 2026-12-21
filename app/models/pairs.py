"""짝꿍 관계 모델 (docs/erd.dbml)."""

from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class PairStatus(StrEnum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    ENDED = "ENDED"


class Pair(models.Model):
    id = fields.BigIntField(primary_key=True)

    requester = fields.ForeignKeyField(
        "models.User",
        related_name="pair_requests",
        on_delete=fields.CASCADE,
    )

    partner = fields.ForeignKeyField(
        "models.User",
        related_name="pair_invitations",
        on_delete=fields.SET_NULL,
        null=True,
    )

    invite_code = fields.CharField(
        max_length=128,
        unique=True,
    )

    pair_key = fields.CharField(
        max_length=50,
        unique=True,
        null=True,
    )

    status = fields.CharEnumField(
        enum_type=PairStatus,
        default=PairStatus.PENDING,
    )

    accepted_at = fields.DatetimeField(null=True)

    # 이메일 초대 (api.md 8-2·8-3b·8-4b, 12/18). 셋 다 null 허용: 기존 행·공유 링크는 비어 있음
    invitee_user: fields.ForeignKeyNullableRelation["User"] = fields.ForeignKeyField(  # 컬럼 invitee_user_id
        "models.User",
        related_name="pair_email_invites",
        on_delete=fields.SET_NULL,
        null=True,
    )  # 받는 사람이 가입한 활성 회원일 때만. 미가입이면 null → 메일 링크를 가진 사람이 수락 (12/21)
    token_hash = fields.CharField(max_length=64, unique=True, null=True)  # 토큰 SHA-256 hex, 원문은 저장 안 함
    is_email_invite = fields.BooleanField(null=True)  # true만 이메일 초대. null·false는 공유 링크

    updated_at = fields.DatetimeField(auto_now=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "pairs"
