"""서비스 개선용 이용 기록 모델 (docs/erd.dbml, api.md 2-10). 선택 동의를 켠 회원만 남김."""

from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields, models

if TYPE_CHECKING:
    from app.models.users import User


class UsageStep(StrEnum):
    """세는 행동. 여기 없는 이름은 저장하지 않음. 건강 정보, 질문 내용, 직접 쓴 글은 담지 않음."""

    CHALLENGE_TAB_OPENED = "CHALLENGE_TAB_OPENED"
    CHALLENGE_OPENED = "CHALLENGE_OPENED"
    CHALLENGE_HABIT_PICKED = "CHALLENGE_HABIT_PICKED"
    CHALLENGE_CREATED = "CHALLENGE_CREATED"
    CHAT_OPENED = "CHAT_OPENED"
    CHAT_ASKED = "CHAT_ASKED"
    SURVEY_OPENED = "SURVEY_OPENED"
    SURVEY_COMPLETED = "SURVEY_COMPLETED"


class UsageCount(models.Model):
    """회원, 행동, 날짜마다 한 행. 누른 시각은 남기지 않고 횟수만 더함."""

    id = fields.BigIntField(primary_key=True)
    user: fields.ForeignKeyRelation["User"] = fields.ForeignKeyField(
        "models.User", related_name="usage_counts", on_delete=fields.CASCADE
    )
    step = fields.CharEnumField(UsageStep, max_length=30)
    used_on = fields.DateField(db_index=True)  # 한국 날짜. 최근 7일 집계, 90일 지난 행 지우기
    use_count = fields.IntField(default=0)

    user_id: int  # 외래키 id 칸 (타입 검사용 선언만)

    class Meta:
        table = "usage_counts"
        unique_together = (("user_id", "step", "used_on"),)
