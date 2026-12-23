"""챌린지 완료 물방울 지급 이력 모델 (docs/erd.dbml, api.md 8-14, REQ-CHAL-005).

잔액 칸은 두지 않음. 본인 행의 amount 합이 잔액 (erd.md "물방울 보상 결정").
"""

from typing import TYPE_CHECKING

from tortoise import fields, models

from app.models.challenge_checks import RewardMode

if TYPE_CHECKING:
    from app.models.challenges import Challenge
    from app.models.users import User


class DropReward(models.Model):
    id = fields.BigIntField(primary_key=True)

    # 실제 계정 삭제(14-6)는 users 행을 남겨서 CASCADE가 안 돎 → 삭제 처리에서 직접 지움
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="drop_rewards", on_delete=fields.CASCADE
    )
    # 챌린지가 지워져도 이미 준 물방울(이력·잔액)은 남김 (12/23 지희 결정)
    challenge: fields.ForeignKeyNullableRelation["Challenge"] = fields.ForeignKeyField(
        "models.Challenge", related_name="drop_rewards", on_delete=fields.SET_NULL, null=True
    )

    reward_date = fields.DateField()  # 보상한 완료 날짜 (= challenge_checks.checked_on)
    reward_mode = fields.CharEnumField(enum_type=RewardMode, max_length=5)  # 지급할 때 체크 행 값을 복사
    amount = fields.SmallIntField()  # SOLO 1, PAIR·GROUP 2 (drop_reward_rules.REWARD_AMOUNT)
    created_at = fields.DatetimeField(auto_now_add=True)  # 지급 시각

    # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만. DB 변경 없음)
    user_id: int
    challenge_id: int | None

    class Meta:
        table = "drop_rewards"
        # 같은 사람·챌린지·날짜는 한 번만. 지워진 챌린지(null)의 행끼리는 막지 않음 (MySQL 유니크)
        unique_together = (("user", "challenge", "reward_date"),)
