"""물방울 통합 원장 모델 (docs/erd.dbml, api.md 8-15, REQ-CHAL-005).

가입 보상, 챌린지 보상, 쓰기(음수)를 모두 이 표 하나에 남김. 잔액 칸은 두지 않고 본인 행의 amount 합이 잔액
(erd.md "물방울 원장 결정"). 원장에 쓰는 코드는 먼저 그 사용자의 users 행을 잠금 (api.md 8-15 "잠금 규칙").
"""

from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

from app.models.challenge_checks import RewardMode

if TYPE_CHECKING:
    from app.models.challenges import Challenge
    from app.models.users import User


class DropSource(StrEnum):
    SIGNUP = "SIGNUP"  # 가입 축하 10개 (사용자당 한 번)
    CHALLENGE = "CHALLENGE"  # 챌린지 완료 보상 (0~2개, 하루 한도 5개)
    GARDEN = "GARDEN"  # 정원 쓰기 (음수, 김지연 쓰기 API)
    GAME = "GAME"  # 미니게임 쓰기 (음수, 김지연 쓰기 API)


class DropTransaction(models.Model):
    id = fields.BigIntField(primary_key=True)

    # 실제 계정 삭제(14-6)는 users 행을 남겨서 CASCADE가 안 돎 → 삭제 처리에서 직접 지움
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="drop_transactions", on_delete=fields.CASCADE
    )
    source = fields.CharEnumField(enum_type=DropSource, max_length=10)
    amount = fields.SmallIntField()  # 실제로 바뀐 개수. 받은 것 0 이상, 쓴 것 음수
    # 사용자 안에서 유니크 (NOT NULL이라 MySQL의 "NULL끼리는 유니크로 안 막음"에 걸리지 않음)
    # signup / challenge:{challenge_id}:{reward_date} / 쓰기 API의 요청 id
    idempotency_key = fields.CharField(max_length=64)

    # 아래 셋은 CHALLENGE 행에만 값이 있음
    # 챌린지가 지워져도 이미 준 물방울(이력·잔액)은 남김 (12/23 지희 결정)
    challenge: fields.ForeignKeyNullableRelation["Challenge"] = fields.ForeignKeyField(
        "models.Challenge", related_name="drop_transactions", on_delete=fields.SET_NULL, null=True
    )
    reward_date = fields.DateField(null=True)  # 보상한 완료 날짜 (= challenge_checks.checked_on)
    reward_mode = fields.CharEnumField(enum_type=RewardMode, max_length=5, null=True)  # 체크 행 값을 복사

    created_at = fields.DatetimeField(auto_now_add=True)  # 원장에 들어간 시각

    # 외래키 id 칸 (Tortoise가 만들어 줌, 타입 검사용 선언만. DB 변경 없음)
    user_id: int
    challenge_id: int | None

    class Meta:
        table = "drop_transactions"
        unique_together = (
            ("user", "idempotency_key"),
            # 같은 사람·챌린지·날짜는 한 번만. challenge_id가 null인 행(가입·쓰기·지워진 챌린지)끼리는 막지 않음
            ("user", "challenge", "reward_date"),
        )
