"""챌린지 완료 체크 기록 모델 (docs/erd.dbml)."""

from enum import StrEnum

from tortoise import fields, models


class RewardMode(StrEnum):
    """체크할 때 정하는 물방울 보상 유형 (api.md 8-15). 화면용 mode(8-9)와 판정 규칙이 다름."""

    SOLO = "SOLO"
    PAIR = "PAIR"
    GROUP = "GROUP"


class ChallengeCheck(models.Model):
    id = fields.BigIntField(primary_key=True)

    challenge = fields.ForeignKeyField(
        "models.Challenge",
        related_name="checks",
        on_delete=fields.CASCADE,
    )

    user = fields.ForeignKeyField(
        "models.User",
        related_name="challenge_checks",
        on_delete=fields.CASCADE,
    )

    checked_on = fields.DateField()
    # 체크를 새로 만들 때의 보상 유형 (api.md 8-10·8-15, 12/23 확정). 배포 전 행은 null → 물방울 지급 안 함
    reward_mode = fields.CharEnumField(enum_type=RewardMode, max_length=5, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "challenge_checks"
        unique_together = (("challenge_id", "user_id", "checked_on"),)
