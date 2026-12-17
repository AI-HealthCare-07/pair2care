"""사용자 챌린지 모델 (docs/erd.dbml)."""

from enum import StrEnum

from tortoise import fields, models


class ChallengeStatus(StrEnum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    ENDED = "ENDED"


class Challenge(models.Model):
    id = fields.BigIntField(primary_key=True)

    created_by = fields.ForeignKeyField(
        "models.User",
        related_name="created_challenges",
        on_delete=fields.CASCADE,
    )

    challenge_template = fields.ForeignKeyField(
        "models.ChallengeTemplate",
        related_name="challenges",
        on_delete=fields.SET_NULL,
        null=True,
    )

    pair = fields.ForeignKeyField(
        "models.Pair",
        related_name="challenges",
        on_delete=fields.SET_NULL,
        null=True,
    )

    title = fields.CharField(max_length=100)
    times_per_week = fields.IntField()
    starts_on = fields.DateField()
    ends_on = fields.DateField(null=True)

    status = fields.CharEnumField(
        enum_type=ChallengeStatus,
        default=ChallengeStatus.ACTIVE,
    )
    # 8-8 end로 일찍 끝낸 시각만 (기간 만료는 채우지 않음, ends_on은 그대로). api.md 8-8·8-9, ERD 12/10 초안
    ended_at = fields.DatetimeField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만. DB 변경 없음)
    created_by_id: int
    pair_id: int | None

    class Meta:
        table = "challenges"
